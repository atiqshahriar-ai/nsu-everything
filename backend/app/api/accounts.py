from uuid import UUID

from fastapi import APIRouter, Request, Response
from psycopg.types.json import Jsonb

from app.api.dependencies import DB, Actor, Paging
from app.core.errors import Problem
from app.core.models import Page, Preferences, Profile, ProfileInput, ProviderName
from app.integrations import oauth
from app.integrations.canvas import Canvas
from app.integrations.oauth import OAuthComplete, OAuthProvider, OAuthStart
from app.integrations.service import (
    ConnectionInput,
    ConnectionView,
    DisconnectResult,
    ScheduleInput,
    connect,
    connection,
    connection_view,
    disconnect,
    refresh,
)
from app.jobs.queue import Accepted, JobView, view
from app.notifications.service import rebuild

router = APIRouter()


def profile_view(row):
    return Profile(
        id=row["owner_id"],
        display_name=row["display_name"],
        settings=Preferences.model_validate(row["settings"]),
    )


@router.get("/me", tags=["Account"])
def me(store: DB) -> Profile:
    return profile_view(store.profile())


@router.put("/me", tags=["Account"])
def onboarding(payload: ProfileInput, store: DB) -> Profile:
    return profile_view(
        store.one(
            """INSERT INTO nsu.profiles(owner_id,display_name) VALUES (%s,%s)
        ON CONFLICT(owner_id) DO UPDATE SET display_name=excluded.display_name,updated_at=now()
        RETURNING *""",
            (store.owner, payload.display_name),
        )
    )


@router.delete("/me", status_code=204, tags=["Account"])
def remove_workspace(request: Request, actor: Actor) -> Response:
    with request.app.state.db.scope(actor) as store:
        store.profile(lock=True)
        credentials = []
        for row in store.all("SELECT provider FROM nsu.connections WHERE owner_id=%s", (actor,)):
            _, secret = disconnect(store, row["provider"], True, request.app.state.vault)
            credentials.append((row["provider"], secret))
        store.run("DELETE FROM nsu.profiles WHERE owner_id=%s", (actor,))
    for provider, secret in credentials:
        oauth.revoke(request.app.state.http, provider, secret)
    return Response(status_code=204)


@router.get("/settings", tags=["Account"])
def settings_view(store: DB) -> Preferences:
    return Preferences.model_validate(store.profile()["settings"])


@router.put("/settings", tags=["Account"])
def update_settings(payload: Preferences, store: DB) -> Preferences:
    profile = store.profile(lock=True)
    previous = Preferences.model_validate(profile["settings"])
    store.run(
        "UPDATE nsu.profiles SET settings=%s,updated_at=now() WHERE owner_id=%s",
        (Jsonb(payload.model_dump(mode="json")), store.owner),
    )
    if previous.notifications != payload.notifications:
        rebuild(store, payload)
    if previous.ai_consent and not payload.ai_consent:
        store.run(
            """UPDATE nsu.jobs SET state='cancelled',payload='{}',lease_until=NULL,lease_token=NULL,
          updated_at=now() WHERE owner_id=%s AND kind<>'sync' AND state IN ('queued','running')""",
            (store.owner,),
        )
    return payload


@router.get("/connections", tags=["Connections"])
def connections(store: DB) -> list[ConnectionView]:
    store.profile()
    return [
        connection_view(row)
        for row in store.all(
            "SELECT * FROM nsu.connections WHERE owner_id=%s ORDER BY provider", (store.owner,)
        )
    ]


@router.put("/connections/{provider}", tags=["Connections"])
def local_connection(
    provider: ProviderName, payload: ConnectionInput, request: Request, actor: Actor
) -> ConnectionView:
    settings = request.app.state.settings
    credential = None
    with request.app.state.db.scope(actor) as store:
        store.profile()
    if provider == "rds3" and payload.mode == "mock" and settings.rds3_mock_port:
        pass
    elif provider == "rds3" and payload.mode == "import" and payload.interval_minutes is None:
        pass
    elif provider == "canvas" and payload.mode == "developer" and settings.canvas_developer_pat:
        if (
            not settings.canvas_base_url
            or not settings.canvas_pat
            or actor not in settings.canvas_developer_ids
        ):
            raise Problem(403, "developer_access_unavailable")
        token = settings.canvas_pat.get_secret_value()
        account = Canvas(request.app.state.http, settings.canvas_base_url).current_user(token)
        credential = {"access_token": token, "account_id": account}
    else:
        raise Problem(409, "connection_mode_unavailable")
    with request.app.state.db.scope(actor) as store:
        return connection_view(
            connect(
                store,
                provider,
                payload.mode,
                payload.interval_minutes,
                credential,
                request.app.state.vault,
            )
        )


@router.put("/connections/{provider}/schedule", tags=["Connections"])
def schedule(provider: ProviderName, payload: ScheduleInput, store: DB) -> ConnectionView:
    row = connection(store, provider, lock=True)
    if row["state"] in {"disconnected", "expired", "blocked"} or row["mode"] == "import":
        raise Problem(409, "sync_connection_unavailable")
    return connection_view(
        store.one(
            """UPDATE nsu.connections SET interval_minutes=%s,
        next_sync_at=now()+(%s * interval '1 minute'),updated_at=now() WHERE owner_id=%s AND id=%s RETURNING *""",
            (payload.interval_minutes, payload.interval_minutes, store.owner, row["id"]),
        )
    )


@router.delete("/connections/{provider}", tags=["Connections"])
def remove_connection(
    provider: ProviderName, request: Request, actor: Actor, purge: bool = False
) -> DisconnectResult:
    with request.app.state.db.scope(actor) as store:
        store.profile(lock=True)
        row, secret = disconnect(store, provider, purge, request.app.state.vault)
    result = oauth.revoke(request.app.state.http, provider, secret)
    return DisconnectResult(
        connection=connection_view(row),
        credentials_removed=True,
        records_removed=purge,
        provider_revocation=result,
    )


@router.post("/connections/{provider}/oauth/start", tags=["Connections"])
def begin_oauth(provider: OAuthProvider, request: Request, store: DB) -> OAuthStart:
    return oauth.start(store, request.app.state.settings, provider)


@router.post("/connections/{provider}/oauth/callback", tags=["Connections"])
def finish_oauth(
    provider: OAuthProvider, payload: OAuthComplete, request: Request, actor: Actor
) -> ConnectionView:
    state = request.app.state
    with state.db.scope(actor) as store:
        verifier = oauth.consume_state(store, provider, payload)
    credential = oauth.exchange(state.settings, state.http, provider, payload, verifier)
    with state.db.scope(actor) as store:
        return connection_view(oauth.complete(store, provider, payload, credential, state.vault))


@router.post("/connections/{provider}/refresh", status_code=202, tags=["Jobs"])
def start_sync(provider: ProviderName, store: DB) -> Accepted:
    return refresh(store, connection(store, provider, lock=True))


@router.get("/sync/jobs", tags=["Jobs"])
def jobs(store: DB, paging: Paging) -> Page[JobView]:
    store.profile()
    return paging.page(
        [
            view(row)
            for row in store.all(
                """SELECT * FROM nsu.jobs WHERE owner_id=%s
      ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s""",
                (store.owner, *paging.args),
            )
        ]
    )


@router.get("/sync/jobs/{job_id}", tags=["Jobs"])
def job_status(job_id: UUID, store: DB) -> JobView:
    return view(
        store.one("SELECT * FROM nsu.jobs WHERE owner_id=%s AND id=%s", (store.owner, job_id), required=True)
    )
