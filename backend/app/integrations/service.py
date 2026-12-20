from datetime import UTC, datetime, timedelta
from hashlib import sha256
from typing import Literal
from uuid import UUID

from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from pydantic import Field

from app.core.errors import Problem
from app.core.models import Model, ProviderName
from app.jobs.queue import enqueue


class ConnectionView(Model):
    id: UUID
    provider: ProviderName
    mode: Literal["live", "mock", "developer", "import"]
    state: Literal["connected", "expired", "blocked", "syncing", "failed", "disconnected"]
    last_success: datetime | None
    interval_minutes: int | None
    next_sync_at: datetime | None
    error_code: str | None
    stale: bool


class ConnectionInput(Model):
    mode: Literal["mock", "developer", "import"]
    interval_minutes: int | None = Field(default=None, ge=15, le=10080)


class ScheduleInput(Model):
    interval_minutes: int | None = Field(default=None, ge=15, le=10080)


class DisconnectResult(Model):
    connection: ConnectionView
    credentials_removed: bool
    records_removed: bool
    provider_revocation: Literal["revoked", "manual_required", "not_applicable"]


def connection_view(row):
    interval = row["interval_minutes"]
    last = row["last_success"]
    return ConnectionView(
        **{key: row[key] for key in ConnectionView.model_fields if key != "stale"},
        stale=row["error_code"] is not None
        or row["state"] in {"expired", "blocked", "failed", "disconnected"}
        or (
            last is not None
            and interval is not None
            and last < datetime.now(UTC) - timedelta(minutes=2 * interval)
        ),
    )


def connection(store, provider, *, lock=False):
    return store.one(
        "SELECT * FROM nsu.connections WHERE owner_id=%s AND provider=%s" + (" FOR UPDATE" if lock else ""),
        (store.owner, provider),
        required=True,
    )


class Vault:
    def __init__(self, keys):
        self.cipher = MultiFernet([Fernet(key.get_secret_value().encode()) for key in keys]) if keys else None

    def encode(self, credential):
        import json

        if self.cipher is None:
            raise Problem(503, "credential_storage_unavailable")
        return self.cipher.encrypt(json.dumps(credential, ensure_ascii=False).encode())

    def decode(self, encoded):
        import json

        if self.cipher is None:
            raise Problem(503, "credential_storage_unavailable")
        try:
            return json.loads(self.cipher.decrypt(encoded))
        except InvalidToken:
            raise Problem(503, "credential_storage_unavailable") from None


def credential_for(store, row, vault):
    result = store.one(
        "SELECT ciphertext FROM nsu.credentials WHERE owner_id=%s AND connection_id=%s",
        (store.owner, row["id"]),
    )
    return vault.decode(result["ciphertext"]) if result else {}


def save_credential(store, row, credential, vault):
    store.run(
        """INSERT INTO nsu.credentials(owner_id,connection_id,ciphertext) VALUES (%s,%s,%s)
        ON CONFLICT (connection_id) DO UPDATE SET ciphertext=excluded.ciphertext""",
        (store.owner, row["id"], vault.encode(credential)),
    )


def connect(store, provider, mode, interval, credential=None, vault=None):
    store.profile(lock=True)
    old = store.one(
        "SELECT * FROM nsu.connections WHERE owner_id=%s AND provider=%s FOR UPDATE", (store.owner, provider)
    )
    fingerprint = (
        sha256(f"{store.owner}:{provider}:{credential['account_id']}".encode()).hexdigest()
        if credential
        else None
    )
    if old and credential:
        if old["account_fingerprint"] and old["account_fingerprint"] != fingerprint:
            raise Problem(409, "provider_account_mismatch")
        previous = credential_for(store, old, vault)
        if previous.get("account_id") and previous["account_id"] != credential["account_id"]:
            raise Problem(409, "provider_account_mismatch")
        if previous.get("account_id") == credential["account_id"]:
            credential["cursor"] = previous.get("cursor")
            if not credential.get("refresh_token"):
                credential["refresh_token"] = previous.get("refresh_token")
    if old and old["account_fingerprint"] and old["mode"] != mode:
        raise Problem(409, "connection_mode_conflict")
    row = store.one(
        """INSERT INTO nsu.connections(owner_id,provider,mode,state,interval_minutes,next_sync_at,account_fingerprint)
          VALUES (%s,%s,%s,'connected',%s,now()+(%s * interval '1 minute'),%s)
          ON CONFLICT (owner_id,provider) DO UPDATE SET
            mode=excluded.mode,state='connected',generation=gen_random_uuid(),error_code=NULL,
            account_fingerprint=excluded.account_fingerprint,
            interval_minutes=excluded.interval_minutes,next_sync_at=excluded.next_sync_at,updated_at=now()
          RETURNING *""",
        (store.owner, provider, mode, interval, interval, fingerprint),
    )
    if old:
        cancel_sync(store, row["id"])
    if credential:
        save_credential(store, row, credential, vault)
    store.audit("connection.connected", row["id"])
    return row


def cancel_sync(store, connection_id):
    store.run(
        """UPDATE nsu.jobs SET state='cancelled',lease_until=NULL,lease_token=NULL,
        payload='{}',updated_at=now() WHERE owner_id=%s AND connection_id=%s
        AND state IN ('queued','running')""",
        (store.owner, connection_id),
    )


def disconnect(store, provider, purge, vault):
    from psycopg import sql

    from app.database.store import Table

    row = connection(store, provider, lock=True)
    try:
        credential = credential_for(store, row, vault)
    except Problem as exc:
        if exc.code != "credential_storage_unavailable":
            raise
        credential = {"unreadable_grant": True}
    store.run("DELETE FROM nsu.credentials WHERE owner_id=%s AND connection_id=%s", (store.owner, row["id"]))
    store.run("DELETE FROM nsu.oauth_states WHERE owner_id=%s AND provider=%s", (store.owner, provider))
    cancel_sync(store, row["id"])
    if purge:
        store.run("DELETE FROM nsu.jobs WHERE owner_id=%s AND connection_id=%s", (store.owner, row["id"]))
        for table in Table:
            store.run(
                sql.SQL("DELETE FROM nsu.{} WHERE owner_id=%s AND connection_id=%s").format(
                    sql.Identifier(table.value)
                ),
                (store.owner, row["id"]),
            )
        store.run(
            "DELETE FROM nsu.course_mappings WHERE owner_id=%s AND connection_id=%s", (store.owner, row["id"])
        )
    updated = store.one(
        """UPDATE nsu.connections SET state='disconnected',generation=gen_random_uuid(),
        next_sync_at=NULL,last_success=CASE WHEN %s THEN NULL ELSE last_success END,
        account_fingerprint=CASE WHEN %s THEN NULL ELSE account_fingerprint END,error_code=NULL,updated_at=now()
        WHERE owner_id=%s AND id=%s RETURNING *""",
        (purge, purge, store.owner, row["id"]),
    )
    store.audit("connection.purged" if purge else "connection.disconnected", row["id"])
    return updated, credential


def refresh(store, row):
    if row["state"] in {"disconnected", "expired", "blocked"} or row["mode"] == "import":
        raise Problem(409, "sync_connection_unavailable")
    return enqueue(store, "sync", "sync:" + str(row["id"]), {"generation": str(row["generation"])}, row["id"])


def schedule_due(db):
    with db.dispatch() as conn:
        rows = conn.execute("""SELECT id,owner_id FROM nsu.connections
            WHERE next_sync_at<=now() AND state IN ('connected','failed','syncing')
            ORDER BY next_sync_at LIMIT 30""").fetchall()
    for candidate in rows:
        with db.scope(candidate["owner_id"]) as store:
            row = store.one(
                """SELECT * FROM nsu.connections WHERE owner_id=%s AND id=%s
                AND next_sync_at<=now() AND state IN ('connected','failed','syncing') FOR UPDATE SKIP LOCKED""",
                (store.owner, candidate["id"]),
            )
            if row:
                refresh(store, row)
                store.run(
                    """UPDATE nsu.connections SET next_sync_at=now()+(interval_minutes * interval '1 minute')
                    WHERE owner_id=%s AND id=%s""",
                    (store.owner, row["id"]),
                )
