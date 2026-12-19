import argparse
import logging
import signal
from threading import Event

import httpx
import psycopg
from pydantic import ValidationError

from app.ai import workflows
from app.ai.provider import provider_for
from app.core.config import Settings
from app.core.errors import Problem, Retryable
from app.database.store import Database
from app.integrations import sync
from app.integrations.service import Vault, schedule_due
from app.jobs.queue import MAX_ATTEMPTS, claim, finish

LOGGER = logging.getLogger("nsu.worker")


class Worker:
    def __init__(self, db, settings, http, ai=None):
        self.db, self.settings, self.http = db, settings, http
        self.vault = Vault(settings.credential_keys)
        self.ai = ai if ai is not None else provider_for(settings)

    def once(self):
        schedule_due(self.db)
        claimed = claim(self.db)
        if not claimed:
            return False
        owner = claimed["owner_id"]
        with self.db.scope(owner) as store:
            job = store.one(
                """SELECT * FROM nsu.jobs WHERE owner_id=%s AND id=%s AND lease_token=%s""",
                (owner, claimed["id"], claimed["lease_token"]),
            )
        if job is None:
            return True
        try:
            if job["attempt"] > MAX_ATTEMPTS:
                raise Problem(503, "job_attempts_exhausted")
            if job["kind"] == "sync":
                self._sync(owner, job)
            else:
                self._ai(owner, job)
        except Retryable as exc:
            delay = max(exc.delay, 15 * 2 ** (job["attempt"] - 1)) if job["attempt"] < MAX_ATTEMPTS else None
            self._fail(owner, job, exc.code, delay)
        except Problem as exc:
            if exc.code not in {"job_lease_lost", "connection_changed"}:
                self._fail(owner, job, exc.code)
        except psycopg.Error:
            LOGGER.warning("worker database transaction interrupted")
            # Leave the lease for recovery. Atomic writes are already rolled back.
        except (ValidationError, KeyError, ValueError, TypeError, OverflowError):
            self._fail(owner, job, "invalid_job_or_provider_data")
        except Exception:
            LOGGER.warning("worker adapter failed", extra={"job_kind": job["kind"]})
            self._fail(owner, job, "job_processing_failed")
        return True

    def _sync(self, owner, job):
        with self.db.scope(owner) as store:
            row, credential = sync.prepare(store, job, self.vault)
        batch, credential = sync.fetch(
            self.db, owner, job, row, credential, self.settings, self.http, self.vault
        )
        with self.db.scope(owner) as store:
            result = sync.apply(store, job, batch, credential, self.vault)
            finish(store, job, result=result)

    def _ai(self, owner, job):
        if self.ai is None:
            raise Problem(503, "ai_unavailable")
        with self.db.scope(owner) as store:
            workflows.consent(store, self.settings)
            source = workflows.prepare(store, job)
        digest = None
        if source is None:
            source, digest = workflows.extract_outline(job["payload"], self.settings.upload_limit)
        with self.db.scope(owner) as store:
            workflows.consent(store, self.settings)
        result = self.ai.generate(job["kind"], source, workflows.SCHEMAS[job["kind"]])
        result = workflows.SCHEMAS[job["kind"]].model_validate(result)
        with self.db.scope(owner) as store:
            stored = workflows.apply(store, job, source, result, self.settings, digest)
            finish(store, job, result=stored)

    def _fail(self, owner, job, code, delay=None):
        LOGGER.info("job outcome", extra={"job_id": str(job["id"]), "code": code})
        try:
            with self.db.scope(owner) as store:
                if job["kind"] == "sync":
                    sync.record_failure(store, job, code, delay is not None)
                finish(store, job, error=code, delay=delay)
        except Problem as exc:
            if exc.code not in {"job_lease_lost", "connection_changed", "record_not_found"}:
                raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    settings = Settings()
    if not settings.worker_database_url:
        parser.error("NSU_WORKER_DATABASE_URL is required")
    db = Database(settings.worker_database_url.get_secret_value(), maximum=4)
    db.open()
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        with httpx.Client(timeout=httpx.Timeout(8, connect=4), follow_redirects=False) as http:
            worker = Worker(db, settings, http)
            while not stop.is_set():
                try:
                    worked = worker.once()
                except (psycopg.Error, psycopg.OperationalError):
                    if args.once:
                        raise
                    LOGGER.warning("worker database unavailable")
                    worked = False
                if args.once:
                    break
                if not worked:
                    stop.wait(2)
    finally:
        db.close()


if __name__ == "__main__":
    main()
