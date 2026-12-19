from datetime import datetime
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

from app.core.errors import Problem
from app.core.models import Model

Kind = Literal["sync", "inbox", "outline", "planner"]
JobState = Literal["queued", "running", "succeeded", "failed", "cancelled"]
MAX_ATTEMPTS = 4


class JobView(Model):
    id: UUID
    kind: Kind
    state: JobState
    attempt: int
    available_at: datetime
    created_at: datetime
    updated_at: datetime
    error_code: str | None
    connection_id: UUID | None
    result: dict[str, UUID | int | str] | None


class Accepted(Model):
    job_id: UUID
    state: JobState
    status_url: str = Field(description="Poll this endpoint using the application's bearer token")


def view(row):
    return JobView.model_validate({key: row[key] for key in JobView.model_fields})


def enqueue(store, kind, key, payload, connection_id=None):
    row = store.one(
        """INSERT INTO nsu.jobs(owner_id,kind,dedupe_key,payload,connection_id) VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (owner_id,dedupe_key) WHERE state IN ('queued','running')
        DO NOTHING RETURNING id,state""",
        (store.owner, kind, key, Jsonb(payload), connection_id),
    )
    if row is None:
        row = store.one(
            """SELECT id,state FROM nsu.jobs WHERE owner_id=%s AND dedupe_key=%s
            ORDER BY created_at DESC,id DESC LIMIT 1""",
            (store.owner, key),
            required=True,
        )
    return Accepted(job_id=row["id"], state=row["state"], status_url=f"/api/v1/sync/jobs/{row['id']}")


def ai_enqueue(store, settings, kind, key, payload, connection_id=None):
    from app.core.models import Preferences

    profile = store.profile(lock=True)
    if settings.ai_provider == "disabled":
        raise Problem(503, "ai_unavailable")
    if settings.ai_provider == "gemini" and not Preferences.model_validate(profile["settings"]).ai_consent:
        raise Problem(403, "ai_consent_required")
    usage = store.one(
        """SELECT count(*) AS n FROM nsu.jobs WHERE owner_id=%s
        AND kind IN ('outline','inbox','planner') AND created_at >= now() - interval '1 day'""",
        (store.owner,),
    )
    if usage["n"] >= settings.ai_daily_limit:
        raise Problem(429, "ai_daily_limit")
    return enqueue(store, kind, key, payload, connection_id)


def claim(db):
    from uuid import uuid4

    token = uuid4()
    with db.dispatch() as conn:
        row = conn.execute(
            """WITH candidate AS (
              SELECT id FROM nsu.jobs WHERE (state='queued' AND available_at<=now())
              OR (state='running' AND lease_until<=now())
              ORDER BY available_at,created_at LIMIT 1 FOR UPDATE SKIP LOCKED
            )
            UPDATE nsu.jobs j SET state='running',attempt=j.attempt+1,
              lease_until=now()+interval '5 minutes',lease_token=%s,updated_at=now()
            FROM candidate WHERE j.id=candidate.id RETURNING j.id,j.owner_id""",
            (token,),
        ).fetchone()
    if row is not None:
        row["lease_token"] = token
    return row


def finish(store, job, *, result=None, error=None, delay=None):
    state = "queued" if delay is not None else "failed" if error else "succeeded"
    changed = store.run(
        """UPDATE nsu.jobs SET state=%s,result=%s,error_code=%s,
          available_at=now()+(%s * interval '1 second'), lease_until=NULL,lease_token=NULL,
          payload=CASE WHEN %s='queued' THEN payload ELSE '{}'::jsonb END,updated_at=now()
        WHERE owner_id=%s AND id=%s AND lease_token=%s AND state='running' AND lease_until>now()""",
        (
            state,
            Jsonb(result) if result is not None else None,
            error,
            delay or 0,
            state,
            store.owner,
            job["id"],
            job["lease_token"],
        ),
    )
    if changed != 1:
        raise Problem(409, "job_lease_lost")
