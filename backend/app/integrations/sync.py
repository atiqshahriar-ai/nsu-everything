from time import monotonic

from app.core.errors import Problem
from app.core.models import Event, Preferences
from app.database.store import Table
from app.integrations.canvas import Canvas
from app.integrations.classroom import Classroom
from app.integrations.gmail import Gmail
from app.integrations.rds3.adapter import LoopbackRDS3
from app.integrations.service import credential_for, save_credential
from app.notifications.service import reconcile, remove_reminder


def adapter(settings, http, row):
    if row["provider"] == "gmail" and settings.gmail_label_ids:
        return Gmail(http, settings.gmail_label_ids)
    if row["provider"] == "classroom":
        return Classroom(http)
    if row["provider"] == "canvas" and settings.canvas_base_url:
        return Canvas(http, settings.canvas_base_url, settings.canvas_term_id)
    if row["provider"] == "rds3" and row["mode"] == "mock" and settings.rds3_mock_port:
        return LoopbackRDS3(settings.rds3_mock_port)
    raise Problem(503, "connector_unavailable")


def current_connection(store, job):
    row = store.one(
        """SELECT * FROM nsu.connections WHERE owner_id=%s AND id=%s FOR UPDATE""",
        (store.owner, job["connection_id"]),
        required=True,
    )
    if str(row["generation"]) != job["payload"].get("generation") or row["state"] == "disconnected":
        raise Problem(409, "connection_changed")
    return row


def prepare(store, job, vault):
    row = current_connection(store, job)
    store.run(
        """UPDATE nsu.connections SET state='syncing',updated_at=now()
        WHERE owner_id=%s AND id=%s""",
        (store.owner, row["id"]),
    )
    return row, credential_for(store, row, vault)


def fetch(db, owner, job, row, creds, settings, http, vault):
    from app.integrations.oauth import renew

    start = monotonic()

    def persist(fresh):
        with db.scope(owner) as store:
            current_connection(store, job)
            save_credential(store, row, fresh, vault)

    connector = adapter(settings, http, row)
    renewed = False
    if row["mode"] == "live":
        fresh = renew(settings, http, row["provider"], creds)
        if fresh != creds:
            persist(fresh)
            renewed = True
        creds = fresh
    try:
        batch = connector.fetch(creds)
    except Problem as exc:
        if (
            exc.code != "provider_expired"
            or row["mode"] != "live"
            or renewed
            or not creds.get("refresh_token")
        ):
            raise
        creds = renew(settings, http, row["provider"], creds, force=True)
        persist(creds)
        batch = connector.fetch(creds)
    if monotonic() - start > 230:
        raise Problem(503, "sync_deadline_exceeded")
    return batch, creds


def _mapping(store, row, course):
    mapping = store.one(
        """SELECT * FROM nsu.course_mappings WHERE owner_id=%s AND connection_id=%s AND source_id=%s""",
        (store.owner, row["id"], course.key),
    )
    if mapping:
        store.run(
            """UPDATE nsu.course_mappings SET
            mapping_confirmed=mapping_confirmed AND source_term IS NOT DISTINCT FROM %s
                AND source_section IS NOT DISTINCT FROM %s,
            source_term=%s,source_section=%s
            WHERE owner_id=%s AND id=%s""",
            (course.term, course.section, course.term, course.section, store.owner, mapping["id"]),
        )
        return mapping["course_id"]
    term = store.one(
        """INSERT INTO nsu.terms(owner_id,label,starts_on,ends_on) VALUES (%s,%s,%s,%s)
        ON CONFLICT (owner_id,label) DO UPDATE SET label=excluded.label RETURNING id""",
        (
            store.owner,
            course.term or f"{row['provider'].title()} · unassigned",
            course.starts_on,
            course.ends_on,
        ),
    )
    canonical = store.one(
        """INSERT INTO nsu.courses(owner_id,term_id,code,title,section)
        VALUES (%s,%s,%s,%s,%s) RETURNING id""",
        (store.owner, term["id"], course.code[:240], course.title[:240], course.section),
    )
    store.run(
        """INSERT INTO nsu.course_mappings(owner_id,connection_id,source_id,source_term,source_section,
        course_id) VALUES (%s,%s,%s,%s,%s,%s)""",
        (store.owner, row["id"], course.key, course.term, course.section, canonical["id"]),
    )
    return canonical["id"]


def apply(store, job, batch, credential, vault):
    profile = store.profile(lock=True)
    row = current_connection(store, job)
    preferences = Preferences.model_validate(profile["settings"])
    mappings = {course.key: _mapping(store, row, course) for course in batch.courses}
    assessments = {}
    for item in batch.items:
        course_id = mappings.get(item.course_key)
        related = {}
        if item.assessment_key:
            related["assessment_id"] = assessments[item.assessment_key]
        saved = store.save(
            item.table,
            item.value.model_dump(mode="json"),
            source=row["mode"],
            course_id=course_id,
            occurred_on=item.day,
            connection_id=row["id"],
            source_id=item.key,
            source_url=item.url,
            external_course_key=item.course_key,
            **related,
        )
        if item.table == Table.ASSESSMENTS:
            assessments[item.key] = saved["id"]
            _assessment_event(store, row, course_id, item, preferences)
    if batch.replace_mock:
        store.run(
            """DELETE FROM nsu.attendance_summaries WHERE owner_id=%s AND connection_id=%s
            AND source='mock' AND NOT(source_id=ANY(%s::text[]))""",
            (store.owner, row["id"], [item.key for item in batch.items]),
        )
    if batch.cursor is not None and credential:
        save_credential(store, row, {**credential, "cursor": batch.cursor}, vault)
    store.run(
        """UPDATE nsu.connections SET state='connected',last_success=now(),error_code=NULL,updated_at=now()
        WHERE owner_id=%s AND id=%s""",
        (store.owner, row["id"]),
    )
    store.audit("sync.succeeded", row["id"])
    return {"records": len(batch.items), "courses": len(batch.courses)}


def _assessment_event(store, row, course_id, item, preferences):
    source_id = "assessment:" + item.key
    assessment = item.value
    if assessment.due_date is None:
        removed = store.one(
            """DELETE FROM nsu.events WHERE owner_id=%s AND connection_id=%s AND source_id=%s
                             RETURNING id""",
            (store.owner, row["id"], source_id),
        )
        if removed:
            remove_reminder(store, removed["id"], "calendar")
        return
    event = Event(
        title=assessment.title,
        kind="deadline",
        day=assessment.due_date,
        starts_at=assessment.due_at,
        classification="confirmed" if row["mode"] != "live" else "official",
    )
    saved = store.save(
        Table.EVENTS,
        event.model_dump(mode="json"),
        course_id=course_id,
        occurred_on=event.day,
        source=row["mode"],
        connection_id=row["id"],
        source_id=source_id,
        source_url=item.url,
        external_course_key=item.course_key,
    )
    reconcile(store, saved, "calendar", preferences)


def record_failure(store, job, code, retry):
    row = current_connection(store, job)
    state = {"provider_blocked": "blocked", "classroom_api_disabled": "blocked", "provider_expired": "expired"}.get(code, "failed")
    store.run(
        """UPDATE nsu.connections SET state=%s,error_code=%s,updated_at=now(),
        next_sync_at=CASE WHEN %s IN ('blocked','expired') THEN NULL ELSE next_sync_at END
        WHERE owner_id=%s AND id=%s""",
        (state, code, state, store.owner, row["id"]),
    )
    store.audit("sync.retry" if retry else "sync.failed", row["id"])
