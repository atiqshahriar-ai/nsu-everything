from datetime import date
from http.server import ThreadingHTTPServer
from threading import Thread

import httpx
import pytest
from app.database.store import Database, Table
from app.integrations.base import Client
from app.integrations.canvas import Canvas
from app.integrations.classroom import Classroom
from app.integrations.gmail import Gmail
from app.integrations.rds3.consumer import validate
from app.integrations.rds3.mock_server import SNAPSHOT, Handler
from app.jobs.worker import Worker
from app.main import create_app
from fastapi.testclient import TestClient

from scripts.dev import seed


def test_gmail_incremental_and_least_ingest_scope():
    seen = []

    def provider(req):
        seen.append(req)
        if req.url.path.endswith("/profile"):
            return httpx.Response(200, json={"historyId": "19"})
        if req.url.path.endswith("/history"):
            assert req.url.params["startHistoryId"] == "10"
            if req.url.params.get("pageToken") == "two":
                return httpx.Response(
                    200, json={"history": [{"messagesAdded": [{"message": {"id": "unlabeled"}}]}]}
                )
            return httpx.Response(
                200,
                json={"history": [{"labelsAdded": [{"message": {"id": "visible"}}]}], "nextPageToken": "two"},
            )
        return httpx.Response(
            200,
            json={
                "labelIds": ["academic"] if req.url.path.endswith("visible") else [],
                "internalDate": "1700000000000",
                "snippet": "Fictional",
                "payload": {"mimeType": "text/plain", "body": {"data": "VGV4dCB3aXRoIFVuaWNvZGUg4piD"}},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        batch = Gmail(client, ["academic"]).fetch({"access_token": "synthetic", "cursor": "10"})
    assert batch.cursor == "19"
    assert [(item.key, item.value.body) for item in batch.items] == [("visible", "Text with Unicode ☃")]
    assert all(request.method == "GET" for request in seen)


def test_classroom_pagination_and_student_result_are_scoped():
    def provider(req):
        path = req.url.path
        if path == "/v1/courses":
            if req.url.params.get("pageToken"):
                return httpx.Response(200, json={"courses": [{"id": "B", "name": "Fictional B"}]})
            return httpx.Response(
                200,
                json={
                    "courses": [{"id": "A", "name": "Fictional A", "section": "1"}],
                    "nextPageToken": "second",
                },
            )
        if path == "/v1/courses/A/announcements":
            return httpx.Response(200, json={"announcements": [{"id": "n", "text": "Fictional notice"}]})
        if path == "/v1/courses/A/courseWork":
            return httpx.Response(
                200,
                json={
                    "courseWork": [
                        {
                            "id": "quiz",
                            "title": "Quiz",
                            "maxPoints": 10,
                            "dueDate": {"year": 2026, "month": 1, "day": 8},
                        }
                    ]
                },
            )
        if path.endswith("/studentSubmissions"):
            assert req.url.params["userId"] == "me"
            return httpx.Response(
                200, json={"studentSubmissions": [{"state": "RETURNED", "assignedGrade": 0}]}
            )
        if path == "/v1/courses/A/courseWorkMaterials":
            return httpx.Response(200, json={"courseWorkMaterial": [{"id": "outline", "title": "Outline"}]})
        return httpx.Response(200, json={})

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        batch = Classroom(client).fetch({"access_token": "fictional"})
    assert {item.key for item in batch.courses} == {"A", "B"}
    assert batch.courses[0].section == "1"
    assessment = next(item for item in batch.items if item.table == Table.ASSESSMENTS)
    result = next(item for item in batch.items if item.table == Table.RESULTS)
    assert assessment.value.due_date == date(2026, 1, 8) and assessment.value.due_at is None
    assert result.value.state == "actual" and result.value.score == 0
    assert any(item.table == Table.MATERIALS for item in batch.items)


def test_canvas_terms_pagination_and_reported_grades():
    def response(request):
        path = request.url.path
        if path == "/api/v1/courses" and request.url.params.get("page") == "2":
            return httpx.Response(200, json=[])
        if path == "/api/v1/courses":
            return httpx.Response(
                200,
                headers={"link": '<https://canvas.example/api/v1/courses?page=2>; rel="next"'},
                json=[
                    {
                        "id": 7,
                        "name": "Prior course",
                        "term": {"id": 1, "name": "Fall"},
                        "enrollments": [
                            {"id": 8, "enrollment_state": "completed", "computed_final_grade": "B"}
                        ],
                    }
                ],
            )
        if path.endswith("/files"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 8,
                        "display_name": "Private",
                        "locked_for_user": True,
                        "url": "https://canvas.example/files/8?verifier=fake",
                    }
                ],
            )
        if path.endswith("/assignments"):
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 2,
                        "name": "Quiz",
                        "due_at": "2026-11-15T21:00:00Z",
                        "points_possible": 5,
                        "submission": {"score": 3},
                    }
                ],
            )
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        batch = Canvas(client, "https://canvas.example").fetch({"access_token": "synthetic"})
    assert batch.courses[0].term == "Fall [1]"
    file = next(entry for entry in batch.items if entry.table == Table.MATERIALS)
    assert file.value.access == "restricted" and "verifier" not in file.url
    assessment = next(entry for entry in batch.items if entry.table == Table.ASSESSMENTS)
    assert assessment.value.due_date == date(2026, 11, 16)
    assert any(entry.table == Table.COURSE_GRADES and entry.value.grade == "B" for entry in batch.items)


def test_link_pagination_refuses_cross_origin():
    routed = []

    def provider(req):
        routed.append(req.url.host)
        return httpx.Response(200, json=[], headers={"link": '<https://elsewhere.example/api>; rel="next"'})

    from app.core.errors import Problem

    with (
        httpx.Client(transport=httpx.MockTransport(provider)) as client,
        pytest.raises(Problem, match="unsafe_provider_link"),
    ):
        list(Client("https://canvas.example", client, "fictional").canvas_pages("/api"))
    assert routed == ["canvas.example"]


def test_restored_rds_reader_rejects_invalid_contract():
    assert validate({"source": "mock", "snapshot": None}) is None
    assert validate(SNAPSHOT)["courses"][0]["course_id"] == "fiction-01"
    for attended in (True, 11, -1):
        invalid = {
            **SNAPSHOT["snapshot"],
            "attendance": [{"course_id": "fiction-01", "attended": attended, "held": 10}],
        }
        with pytest.raises(ValueError, match="Invalid attendance counts"):
            validate({"source": "mock", "snapshot": invalid})


def test_loopback_snapshot_worker_idempotent(setup):
    settings, _ = setup
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        settings = settings.model_copy(update={"rds3_mock_port": server.server_port})
        http = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(503)))
        database = Database(settings.worker_database_url.get_secret_value())
        database.open()
        auth = {"Authorization": "Bearer demo-alice"}
        try:
            app = create_app(settings, http=http)
            with TestClient(app) as client:
                seed(app.state.db)
                response = client.put(
                    "/api/v1/connections/rds3", headers=auth, json={"mode": "mock", "interval_minutes": 15}
                )
                assert response.status_code == 200, response.text
                worker = Worker(database, settings, http)
                from app.auth.tokens import DEMO_USERS

                with app.state.db.scope(DEMO_USERS["demo-alice"]) as store:
                    store.run(
                        "UPDATE nsu.connections SET next_sync_at=now() WHERE owner_id=%s", (store.owner,)
                    )
                assert worker.once()
                recorded = client.get("/api/v1/sync/jobs", headers=auth).json()["items"]
                assert len(recorded) == 1 and recorded[0]["state"] == "succeeded"
                for _ in range(2):
                    started = client.post("/api/v1/connections/rds3/refresh", headers=auth)
                    assert started.status_code == 202, started.text
                    assert worker.once()
                    job = client.get(started.json()["status_url"], headers=auth).json()
                    assert job["state"] == "succeeded", job
                courses = client.get("/api/v1/courses", headers=auth).json()["items"]
                matching = [course for course in courses if course["code"] == "DEMO201"]
                assert len(matching) == 1
                course = matching[0]["id"]
                response = client.get(f"/api/v1/attendance/{course}", headers=auth)
                assert response.status_code == 200, response.text
                metrics = response.json()
                assert metrics["metrics"]["denominator"] == 0
                assert metrics["source_summaries"][0]["data"] == {"attended": 8, "held": 10}
                assert metrics["source_summaries"][0]["provenance"]["source"] == "mock"
        finally:
            database.close()
            http.close()
            server.shutdown()
            thread.join(timeout=2)


def test_canvas_current_user_module_items_and_rate_limiting():
    from app.core.errors import Problem, Retryable

    setting = "ok"

    def provider(request):
        path = request.url.path
        if path.endswith("/profile"):
            return httpx.Response(200, json={"id": 100})
        if path.endswith("/courses"):
            assert request.url.params.get_list("state[]") == ["available", "completed"]
            return httpx.Response(200, json=[{"id": 4, "course_code": "FIC", "name": "Fictional"}])
        if path.endswith("/modules"):
            return httpx.Response(200, json=[{"id": 3, "state": "locked", "name": "Fictional unit"}])
        if path.endswith("/modules/3/items"):
            if setting == "limited":
                return httpx.Response(403, headers={"Retry-After": "60"})
            return httpx.Response(
                200,
                json=[
                    {
                        "id": 7,
                        "title": "Fictional outline",
                        "type": "File",
                        "html_url": "https://canvas.example/courses/4/modules/items/7?verifier=ephemeral",
                    }
                ],
            )
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        adapter = Canvas(client, "https://canvas.example")
        batch = adapter.fetch({"access_token": "test", "account_id": "100"})
        item = next(row for row in batch.items if row.key.endswith("item:7"))
        assert item.value.access == "restricted" and "verifier" not in item.url
        with pytest.raises(Problem, match="provider_account_mismatch"):
            adapter.fetch({"access_token": "test", "account_id": "101"})
        setting = "limited"
        with pytest.raises(Retryable, match="provider_rate_limit"):
            adapter.fetch({"access_token": "test", "account_id": "100"})
