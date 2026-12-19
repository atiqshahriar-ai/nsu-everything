"""Local database provisioning and isolated two-student fixtures."""

import argparse
import os
from datetime import datetime, timedelta
from pathlib import Path

import psycopg
from app.academic.models import PolicyData
from app.academic.service import draft
from app.auth.tokens import DEMO_USERS
from app.core.config import DHAKA, Settings
from app.core.models import Assessment, Attendance, Event, Message, Result
from app.database.store import Database, Table
from app.integrations.service import connect
from app.notifications.service import reconcile
from dotenv import dotenv_values
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict

ROOT = Path(__file__).resolve().parents[1]


def provision(connection, api_user, worker_user, api_password=None, worker_password=None):
    for path in sorted((ROOT / "supabase" / "migrations").glob("*.sql")):
        connection.execute(path.read_text(), prepare=False)
    for login, password, roles in (
        (api_user, api_password, ["nsu_app"]),
        (worker_user, worker_password, ["nsu_app", "nsu_dispatch"]),
    ):
        # Literal is required for PostgreSQL role DDL and keeps special characters quoted.
        password_clause = sql.SQL(" PASSWORD {}").format(sql.Literal(password)) if password else sql.SQL("")
        connection.execute(
            sql.SQL("CREATE ROLE {} LOGIN NOINHERIT").format(sql.Identifier(login)) + password_clause
        )
        connection.execute(
            sql.SQL("GRANT {} TO {}").format(
                sql.SQL(",").join(map(sql.Identifier, roles)), sql.Identifier(login)
            )
        )


def seed(database, *, reset_only=False, full=False, if_empty=False):
    today = datetime.now(DHAKA).date()
    for name, owner in DEMO_USERS.items():
        with database.scope(owner) as store:
            if if_empty and store.one("SELECT owner_id FROM nsu.profiles WHERE owner_id=%s", (owner,)):
                continue
            store.run("DELETE FROM nsu.profiles WHERE owner_id=%s", (owner,))
            if reset_only:
                continue
            store.run(
                "INSERT INTO nsu.profiles(owner_id,display_name) VALUES (%s,%s)",
                (owner, name.replace("demo-", "").title() + " · synthetic"),
            )
            term = store.one(
                """INSERT INTO nsu.terms(owner_id,label,starts_on,ends_on)
                VALUES (%s,'Fictional current term',%s,%s) RETURNING id""",
                (owner, today - timedelta(days=14), today + timedelta(days=80)),
            )
            course = store.one(
                """INSERT INTO nsu.courses(owner_id,term_id,code,title,section,topics)
              VALUES (%s,%s,'DEMO101','অ্যালগরিদম · Algorithms','01','["Graphs","Trees"]') RETURNING id""",
                (owner, term["id"]),
            )
            course_id = course["id"]
            message = Message(
                title="Fictional exam notice",
                body=f"Exam on {today + timedelta(days=7)}.\nTopics: Graphs and Trees",
                kind="announcement",
            )
            store.save(
                Table.MESSAGES,
                message.model_dump(mode="json"),
                course_id=course_id,
                occurred_on=today,
                source="mock",
                source_id=f"{name}-message",
            )
            policy = draft(
                store,
                course_id,
                PolicyData.model_validate(
                    {
                        "categories": [{"name": "quiz", "weight": 95, "slots": 3, "best_n": 2}],
                        "attendance": {"method": "equal_weight", "marks": 5, "planned_sessions": 24},
                        "thresholds": {"A": 90, "B": 80, "F": 0},
                    }
                ),
            )
            store.run(
                "UPDATE nsu.policies SET state='confirmed',current=true WHERE owner_id=%s AND id=%s",
                (owner, policy.id),
            )
            assessment = Assessment(title="Fictional quiz", category="quiz", maximum=10)
            quiz = store.save(
                Table.ASSESSMENTS, assessment.model_dump(mode="json"), course_id=course_id, source="mock"
            )
            result = Result(state="actual", score=0, classification="student_reported")
            store.save(
                Table.RESULTS,
                result.model_dump(mode="json"),
                course_id=course_id,
                assessment_id=quiz["id"],
                source="mock",
            )
            session = Attendance(day=today - timedelta(days=1), status="missed")
            store.save(
                Table.ATTENDANCE,
                session.model_dump(mode="json"),
                course_id=course_id,
                occurred_on=session.day,
                source="mock",
            )
            event = Event(title="Fictional deadline", day=today + timedelta(days=1), kind="deadline")
            calendar = store.save(
                Table.EVENTS,
                event.model_dump(mode="json"),
                occurred_on=event.day,
                course_id=course_id,
                source="mock",
            )
            reconcile(store, calendar, "calendar")
            connect(store, "rds3", "import", None)
            if full:
                from scripts.demo_data import enrich

                enrich(store, today, name, course_id, term["id"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=["migrate", "seed", "seed-full", "reset"])
    parser.add_argument("--if-empty", action="store_true", help="Keep existing demo profiles and data")
    args = parser.parse_args()
    settings = Settings()
    if settings.environment == "production":
        parser.error("The development command is disabled in production")
    if args.operation == "migrate":
        admin_url = os.getenv("NSU_ADMIN_DATABASE_URL") or dotenv_values(ROOT / ".env").get(
            "NSU_ADMIN_DATABASE_URL"
        )
        if not all((settings.database_url, settings.worker_database_url, admin_url)):
            parser.error("Set the admin, API and worker database URLs. Use an empty development database.")
        api = conninfo_to_dict(settings.database_url.get_secret_value())
        worker = conninfo_to_dict(settings.worker_database_url.get_secret_value())
        with psycopg.connect(admin_url) as connection:
            provision(connection, api["user"], worker["user"], api.get("password"), worker.get("password"))
    else:
        if not settings.demo_auth or not settings.database_url:
            parser.error("Set NSU_DEMO_AUTH=true and the development NSU_DATABASE_URL")
        db = Database(settings.database_url.get_secret_value())
        db.open()
        try:
            seed(
                db,
                reset_only=args.operation == "reset",
                full=args.operation == "seed-full",
                if_empty=args.if_empty,
            )
        finally:
            db.close()
    print(f"{args.operation} complete")


if __name__ == "__main__":
    main()
