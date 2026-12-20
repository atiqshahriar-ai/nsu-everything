from datetime import datetime, timedelta
from decimal import Decimal
from time import perf_counter

import httpx
import psycopg
import pytest
from app.auth.tokens import DEMO_USERS
from app.core.config import DHAKA
from app.database.store import Database, Table
from app.integrations.oauth import SCOPES
from app.jobs.queue import claim
from app.jobs.worker import Worker
from app.main import create_app
from fastapi.testclient import TestClient
from psycopg.errors import InsufficientPrivilege

from scripts.dev import seed

ALICE = {"Authorization": "Bearer demo-alice"}
BOB = {"Authorization": "Bearer demo-bob"}
PREFIX = "/api/v1"


def ok(response, status=200):
    assert response.status_code == status, response.text
    return response.json() if response.content else None


def test_security_and_two_user_rls(demo):
    client, database, worker, _ = demo
    assert ok(client.get("/ready"))["status"] == "ready"
    ok(client.get(PREFIX + "/dashboard"), 401)
    alice = ok(client.get(PREFIX + "/courses", headers=ALICE))["items"][0]
    bob = ok(client.get(PREFIX + "/courses", headers=BOB))["items"][0]
    assert alice["id"] != bob["id"]
    ok(client.get(f"{PREFIX}/courses/{alice['id']}/workspace", headers=BOB), 404)
    ok(
        client.put(
            f"{PREFIX}/courses/{alice['id']}",
            headers=BOB,
            json={key: value for key, value in alice.items() if key != "id"},
        ),
        404,
    )
    owner = DEMO_USERS["demo-bob"]
    with database.scope(owner) as store:
        assert store.one("SELECT id FROM nsu.courses WHERE id=%s", (alice["id"],)) is None
        assert store.run("UPDATE nsu.courses SET title='Cross-user' WHERE id=%s", (alice["id"],)) == 0
        assert store.run("DELETE FROM nsu.courses WHERE id=%s", (alice["id"],)) == 0
    with pytest.raises(InsufficientPrivilege), database.scope(owner) as store:
        store.run(
            "INSERT INTO nsu.terms(owner_id,label) VALUES (%s,'cross-owner')", (DEMO_USERS["demo-alice"],)
        )
    with pytest.raises(InsufficientPrivilege), worker.db.dispatch() as conn:
        conn.execute("SELECT * FROM nsu.credentials")
    with pytest.raises(InsufficientPrivilege), worker.db.dispatch() as conn:
        conn.execute("SELECT payload FROM nsu.jobs")
    with pytest.raises(InsufficientPrivilege), database.dispatch():
        pass


def test_ai_inbox_outline_calendar_and_grades(demo):
    client, _, worker, _ = demo
    dashboard = ok(client.get(PREFIX + "/dashboard", headers=ALICE))
    course = dashboard["courses"][0]["course"]["id"]
    initial = dashboard["courses"][0]["grades"]
    assert initial["classification"] == "estimated"
    metrics = ok(client.get(f"{PREFIX}/attendance/{course}", headers=ALICE))["metrics"]
    assert Decimal(metrics["estimated_loss"]) == Decimal(5) / 24

    message = ok(client.get(PREFIX + "/inbox", headers=ALICE))["items"][0]["id"]
    started = ok(client.post(f"{PREFIX}/inbox/{message}/analysis", headers=ALICE), 202)
    ok(client.get(started["status_url"], headers=BOB), 404)
    assert worker.once()
    job = ok(client.get(started["status_url"], headers=ALICE))
    assert job["state"] == "succeeded", job
    assert job["result"]["engine"] == "synthetic"
    candidate = job["result"]["candidate_id"]
    pending = ok(client.get(f"{PREFIX}/inbox/candidates/{candidate}", headers=ALICE))
    assert pending["data"]["state"] == "pending"
    assert pending["data"]["suggestion"]["event"]["starts_at"] is None
    confirmed = ok(
        client.post(
            f"{PREFIX}/inbox/candidates/{candidate}/review",
            headers=ALICE,
            json={"action": "confirm", "create_event": True},
        )
    )
    event = ok(client.get(f"{PREFIX}/calendar/{confirmed['data']['event_id']}", headers=ALICE))
    assert event["data"]["classification"] == "confirmed" and event["data"]["starts_at"] is None
    assert event["provenance"]["source"] == "ai"
    ok(
        client.post(
            f"{PREFIX}/inbox/candidates/{candidate}/review",
            headers=ALICE,
            json={"action": "confirm", "create_event": True},
        ),
        409,
    )

    bad_upload = client.post(
        PREFIX + "/policies/outline/upload",
        headers=ALICE,
        data={"course_id": course},
        files={"file": ("x.pdf", b"not a PDF", "application/pdf")},
    )
    ok(bad_upload, 415)
    outline = ok(
        client.post(
            PREFIX + "/policies/outline/upload",
            headers=ALICE,
            data={"course_id": course},
            files={
                "file": (
                    "x.txt",
                    b"quiz: 95% (3 assessments, best 2)\n"
                    b"Attendance: 5 marks, 24 equal sessions\nGrade A: 90%\nGrade F: 0%",
                    "text/plain",
                )
            },
        ),
        202,
    )
    assert worker.once()
    job = ok(client.get(outline["status_url"], headers=ALICE))
    assert job["state"] == "succeeded", job
    policy_path = f"{PREFIX}/policies/{job['result']['policy_id']}"
    policy = ok(client.get(policy_path, headers=ALICE))
    assert policy["state"] == "draft" and policy["issues"] == []
    assert policy["policy"]["evidence"]
    blocked = ok(client.get(f"{PREFIX}/grades/{course}", headers=ALICE))
    assert blocked["status"] == "unavailable"
    assert ok(client.post(policy_path + "/review", headers=ALICE, json={"action": "confirm"}))["current"]
    after = ok(client.get(f"{PREFIX}/grades/{course}", headers=ALICE))
    assert after["status"] == "incomplete" and after["contributions"][0]["score"] == "0"

    invalid = ok(
        client.post(
            PREFIX + "/policies",
            headers=ALICE,
            json={"course_id": course, "policy": {"unsupported_rules": ["curve"]}},
        ),
        201,
    )
    ok(
        client.post(f"{PREFIX}/policies/{invalid['id']}/review", headers=ALICE, json={"action": "confirm"}),
        422,
    )


def test_plans_tasks_notifications_and_import(demo):
    client, _, worker, _ = demo
    course = ok(client.get(PREFIX + "/courses", headers=ALICE))["items"][0]["id"]
    day = datetime.now(DHAKA).date().isoformat()
    payload = {
        "course_ids": [course],
        "availability": [{"day": day, "minutes": 45}],
        "goal": "Practice graphs",
    }
    accepted = ok(client.post(PREFIX + "/study-plans/generate", headers=ALICE, json=payload), 202)
    assert worker.once()
    result = ok(client.get(accepted["status_url"], headers=ALICE))
    assert result["state"] == "succeeded", result
    plan_id = result["result"]["plan_id"]
    plan = ok(client.get(f"{PREFIX}/study-plans/{plan_id}", headers=ALICE))
    assert plan["state"] == "draft" and plan["data"]["tasks"]
    ok(client.post(f"{PREFIX}/study-plans/{plan_id}/review", headers=ALICE, json={"action": "accept"}))
    progress = ok(client.get(f"{PREFIX}/study-plans/{plan_id}/progress", headers=ALICE))
    assert progress["total"] == 1 and progress["completed"] == 0
    task = ok(client.get(f"{PREFIX}/tasks", headers=ALICE, params={"plan_id": plan_id}))["items"][0]
    notes = ok(client.get(PREFIX + "/notifications", headers=ALICE))["items"]
    note = next(note for note in notes if note["data"]["target_id"] == task["id"])
    assert ok(client.patch(f"{PREFIX}/notifications/{note['id']}", headers=ALICE, json={"read": True}))[
        "data"
    ]["read"]
    ok(
        client.put(
            f"{PREFIX}/tasks/{task['id']}",
            headers=ALICE,
            json={
                "plan_id": plan_id,
                "course_id": course,
                "task": {**task["data"], "state": "completed"},
            },
        )
    )
    progress = ok(client.get(f"{PREFIX}/study-plans/{plan_id}/progress", headers=ALICE))
    assert progress["completed"] == 1 and progress["metric"] == "student_reported_activity"
    assert not any(
        n["id"] == note["id"] for n in ok(client.get(PREFIX + "/notifications", headers=ALICE))["items"]
    )
    another = ok(client.post(PREFIX + "/study-plans/generate", headers=ALICE, json=payload), 202)
    assert worker.once()
    new_id = ok(client.get(another["status_url"], headers=ALICE))["result"]["plan_id"]
    ok(client.post(f"{PREFIX}/study-plans/{new_id}/review", headers=ALICE, json={"action": "accept"}), 409)

    imported = {
        "authorized": True,
        "attendance": [
            {"external_id": "fixture-s1", "course_id": course, "session": {"day": day, "status": "unknown"}}
        ],
        "history": [
            {
                "external_id": "fixture-h1",
                "course_id": course,
                "result": {
                    "course_key": "ALG",
                    "title": "Algorithms",
                    "term": "Fictional past",
                    "completed_on": day,
                    "credits": 3,
                    "grade": "A",
                },
            }
        ],
    }
    for _ in range(2):
        assert (
            ok(client.post(PREFIX + "/connections/rds3/imports", headers=ALICE, json=imported))["history"]
            == 1
        )
    attendance = ok(client.get(f"{PREFIX}/attendance/{course}", headers=ALICE))
    assert attendance["metrics"]["unknown"] == 1
    unknown = next(
        session for session in attendance["sessions"]["items"] if session["provenance"]["source"] == "import"
    )
    ok(
        client.put(
            f"{PREFIX}/attendance/sessions/{unknown['id']}",
            headers=ALICE,
            json={"day": day, "status": "attended"},
        )
    )
    corrected = ok(client.get(f"{PREFIX}/attendance/{course}", headers=ALICE))
    assert corrected["metrics"]["attended"] == 1 and corrected["metrics"]["denominator"] == 2

    history = ok(client.get(PREFIX + "/analytics/history", headers=ALICE))
    assert len(history["courses"]["items"]) == 1
    scenario = ok(
        client.post(
            PREFIX + "/analytics/gpa-scenarios",
            headers=ALICE,
            json={
                "target_term": "Fictional past",
                "rules": {
                    "confirmed_credit_rules": True,
                    "confirmed_grade_points": True,
                    "confirmed_retake_rules": True,
                    "grade_points": {"A": "4.0"},
                    "retakes": "all_attempts",
                    "history_complete": True,
                },
            },
        )
    )
    assert scenario["classification"] == "simulated" and scenario["cgpa"] == "4.00"
    deleted = ok(client.delete(PREFIX + "/connections/rds3?purge=true", headers=ALICE))
    assert deleted["records_removed"]
    assert not ok(client.get(PREFIX + "/analytics/history", headers=ALICE))["courses"]["items"]


def test_oauth_lease_recovery_rate_limit_and_cache(setup):
    settings, admin_url = setup
    settings = settings.model_copy(
        update={
            "gmail_client_id": "synthetic-oauth-id",
            "gmail_client_secret": __import__("pydantic").SecretStr("fake"),
            "gmail_label_ids": ["Label_1"],
        }
    )
    counter = {"limited": False, "tokens": 0}

    def provider(req):
        if req.url.path == "/token":
            counter["tokens"] += 1
            assert b"code_verifier=" in req.content
            return httpx.Response(
                200,
                json={
                    "access_token": "fictional-access",
                    "refresh_token": "fictional-refresh",
                    "expires_in": 3600,
                    "scope": " ".join(SCOPES["gmail"]),
                },
            )
        if req.url.path == "/v1/userinfo":
            return httpx.Response(200, json={"sub": "fictional-google-student"})
        if req.url.path.endswith("/profile"):
            if counter["limited"]:
                return httpx.Response(429, headers={"Retry-After": "60"})
            return httpx.Response(200, json={"historyId": "56"})
        if req.url.path.endswith("/messages"):
            assert req.url.params["labelIds"] == "Label_1"
            return httpx.Response(200, json={"messages": [{"id": "fiction1"}]})
        if req.url.path.endswith("/messages/fiction1"):
            return httpx.Response(
                200,
                json={
                    "id": "fiction1",
                    "labelIds": ["Label_1"],
                    "snippet": "Message",
                    "internalDate": "1700000000000",
                    "payload": {},
                },
            )
        if req.url.path == "/revoke":
            return httpx.Response(200, json={})
        return httpx.Response(500)

    with httpx.Client(transport=httpx.MockTransport(provider)) as http:
        app = create_app(settings, http=http)
        with TestClient(app) as client:
            seed(app.state.db)
            state = ok(client.post(PREFIX + "/connections/gmail/oauth/start", headers=ALICE))
            from urllib.parse import parse_qs, urlsplit

            params = parse_qs(urlsplit(state["authorization_url"]).query)
            assert params["code_challenge_method"] == ["S256"]
            callback = {"state": params["state"][0], "code": "fictional-code"}
            route = PREFIX + "/connections/gmail/oauth/callback"
            ok(client.post(route, headers=BOB, json=callback), 400)
            result = ok(client.post(route, headers=ALICE, json=callback))
            assert result["state"] == "connected"
            assert "fictional-access" not in str(result)
            ok(client.post(route, headers=ALICE, json=callback), 400)
            assert counter["tokens"] == 1
            with app.state.db.scope(DEMO_USERS["demo-alice"]) as store:
                ciphertext = store.one(
                    "SELECT ciphertext FROM nsu.credentials WHERE owner_id=%s", (store.owner,)
                )["ciphertext"]
                assert b"fictional-access" not in ciphertext
            worker_db = Database(settings.worker_database_url.get_secret_value())
            worker_db.open()
            try:
                worker = Worker(worker_db, settings, http)
                started = perf_counter()
                first = ok(client.post(PREFIX + "/connections/gmail/refresh", headers=ALICE), 202)
                assert perf_counter() - started < 2
                duplicate = ok(client.post(PREFIX + "/connections/gmail/refresh", headers=ALICE), 202)
                assert first["job_id"] == duplicate["job_id"]
                abandoned = claim(worker_db)
                assert str(abandoned["id"]) == first["job_id"]
                with psycopg.connect(admin_url) as admin:
                    admin.execute(
                        "UPDATE nsu.jobs SET lease_until=now()-interval '1 second' WHERE id=%s",
                        (abandoned["id"],),
                    )
                assert worker.once()
                job = ok(client.get(first["status_url"], headers=ALICE))
                assert job["state"] == "succeeded" and job["attempt"] == 2, job
                assert len(ok(client.get(PREFIX + "/inbox?provider=gmail", headers=ALICE))["items"]) == 1
                counter["limited"] = True
                failed = ok(client.post(PREFIX + "/connections/gmail/refresh", headers=ALICE), 202)
                assert worker.once()
                queued = ok(client.get(failed["status_url"], headers=ALICE))
                assert queued["state"] == "queued" and queued["error_code"] == "provider_rate_limit"
                cached = ok(client.get(PREFIX + "/inbox?provider=gmail", headers=ALICE))["items"]
                assert cached[0]["provenance"]["stale"] and cached[0]["provenance"]["last_sync_at"]
                assert ok(client.get(PREFIX + "/dashboard", headers=ALICE))["courses"]
                result = ok(client.delete(PREFIX + "/connections/gmail?purge=true", headers=ALICE))
                assert result["provider_revocation"] == "revoked"
                assert not ok(client.get(PREFIX + "/inbox?provider=gmail", headers=ALICE))["items"]
            finally:
                worker_db.close()


def test_performance_targets_with_cached_prototype_fixture(demo):
    client, db, _, _ = demo
    today = datetime.now(DHAKA).date()
    with db.scope(DEMO_USERS["demo-alice"]) as store:
        term = store.one("SELECT id FROM nsu.terms WHERE owner_id=%s", (store.owner,))
        course = store.one("SELECT id FROM nsu.courses WHERE owner_id=%s", (store.owner,))
        for i in range(4):
            store.run(
                """INSERT INTO nsu.courses(owner_id,term_id,code,title) VALUES (%s,%s,%s,%s)""",
                (store.owner, term["id"], f"DEMO{i}", f"Course {i}"),
            )
        for i in range(100):
            store.save(
                Table.EVENTS,
                {"title": f"Deadline {i}", "kind": "deadline", "day": today.isoformat()},
                course_id=course["id"],
                occurred_on=today,
                source="mock",
            )
            store.save(
                Table.ATTENDANCE,
                {"day": (today - timedelta(days=i)).isoformat(), "status": "unknown"},
                course_id=course["id"],
                occurred_on=today,
                source="mock",
            )
    elapsed = []
    for _ in range(10):
        begin = perf_counter()
        snapshot = ok(client.get(PREFIX + "/dashboard?item_limit=100", headers=ALICE))
        elapsed.append(perf_counter() - begin)
        assert len(snapshot["courses"]) == 5 and len(snapshot["deadlines"]) == 100
    assert sum(trial <= 3 for trial in elapsed) >= 9
    begin = perf_counter()
    ok(client.get(f"{PREFIX}/attendance/{course['id']}", headers=ALICE))
    assert perf_counter() - begin < 1
    print(f"Dashboard latency across 10 local trials: min={min(elapsed):.3f}s max={max(elapsed):.3f}s")


def test_real_ai_consent_gate_cancels_pending_work(setup):
    from pydantic import SecretStr

    settings, _ = setup
    settings = settings.model_copy(update={"ai_provider": "gemini", "gemini_api_key": SecretStr("fictional")})
    app = create_app(settings)
    with TestClient(app) as client:
        seed(app.state.db)
        message = ok(client.get(PREFIX + "/inbox", headers=ALICE))["items"][0]["id"]
        path = f"{PREFIX}/inbox/{message}/analysis"
        assert ok(client.post(path, headers=ALICE), 403)["code"] == "ai_consent_required"
        settings_path = PREFIX + "/settings"
        preferences = ok(client.get(settings_path, headers=ALICE))
        ok(client.put(settings_path, headers=ALICE, json={**preferences, "ai_consent": True}))
        accepted = ok(client.post(path, headers=ALICE), 202)
        ok(client.put(settings_path, headers=ALICE, json={**preferences, "ai_consent": False}))
        assert ok(client.get(accepted["status_url"], headers=ALICE))["state"] == "cancelled"
        with app.state.db.scope(DEMO_USERS["demo-alice"]) as store:
            row = store.one(
                "SELECT payload FROM nsu.jobs WHERE owner_id=%s AND id=%s", (store.owner, accepted["job_id"])
            )
            assert row["payload"] == {}


def test_calendar_keeps_conflicts_and_reconciles_reminder(demo):
    client, _, _, _ = demo
    now = datetime.now(DHAKA).replace(microsecond=0)
    start = now.replace(hour=23, minute=30, second=0) - timedelta(days=2)
    second = start + timedelta(hours=1)
    first = ok(
        client.post(
            PREFIX + "/calendar",
            headers=ALICE,
            json={
                "event": {
                    "title": "Fictional exam",
                    "kind": "exam",
                    "day": start.date().isoformat(),
                    "starts_at": start.isoformat(),
                    "ends_at": (start + timedelta(hours=2)).isoformat(),
                }
            },
        ),
        201,
    )
    other = ok(
        client.post(
            PREFIX + "/calendar",
            headers=ALICE,
            json={
                "event": {
                    "title": "Fictional personal appointment",
                    "kind": "personal",
                    "day": second.date().isoformat(),
                    "starts_at": second.isoformat(),
                }
            },
        ),
        201,
    )
    assert first["id"] in other["conflict_ids"]
    listed = ok(
        client.get(
            PREFIX + "/calendar",
            headers=ALICE,
            params={"start": second.date().isoformat(), "end": second.date().isoformat()},
        )
    )
    assert {first["id"], other["id"]}.issubset({item["id"] for item in listed["items"]})
    reminders = ok(client.get(PREFIX + "/notifications", headers=ALICE))["items"]
    reminder = next(item for item in reminders if item["data"]["target_id"] == first["id"])
    edit = {**first["data"], "title": "Updated fictional exam"}
    ok(client.put(f"{PREFIX}/calendar/{first['id']}", headers=ALICE, json={"event": edit}))
    reminders = ok(client.get(PREFIX + "/notifications", headers=ALICE))["items"]
    updated = [item for item in reminders if item["data"]["target_id"] == first["id"]]
    assert len(updated) == 1 and updated[0]["id"] == reminder["id"]
    assert updated[0]["data"]["title"] == "Updated fictional exam"
