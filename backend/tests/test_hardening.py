import urllib.parse

import httpx
import pytest
from app.core.config import Settings
from app.integrations import oauth
from app.main import create_app
from fastapi.testclient import TestClient
from pydantic import ValidationError

from scripts.dev import seed

ALICE = {"Authorization": "Bearer demo-alice"}


def test_callback_invalidated_during_exchange(setup, monkeypatch):
    settings, _ = setup
    app = create_app(settings)
    with TestClient(app) as client:
        seed(app.state.db)
        from app.auth.tokens import DEMO_USERS

        def exchange(*args):
            with app.state.db.scope(DEMO_USERS["demo-alice"]) as store:
                oauth.start(store, settings, "gmail")
            return {"access_token": "fictional", "account_id": "fictional"}

        monkeypatch.setattr(oauth, "exchange", exchange)
        monkeypatch.setattr(oauth, "_config", lambda *_: ("https://example.org", "/token", "test", "test"))
        prefix = "/api/v1/connections/gmail/oauth"
        url = client.post(prefix + "/start", headers=ALICE).json()["authorization_url"]
        state = urllib.parse.parse_qs(urllib.parse.urlsplit(url).query)["state"][0]
        response = client.post(prefix + "/callback", headers=ALICE, json={"state": state, "code": "code"})
        assert response.status_code == 400
        assert response.json()["code"] == "invalid_oauth_state"
        assert all(
            item["provider"] != "gmail" for item in client.get("/api/v1/connections", headers=ALICE).json()
        )


def test_force_refresh_and_scope_reduction():
    settings = Settings(
        _env_file=None, gmail_client_id="fixture", gmail_client_secret="fixture", gmail_label_ids=["Label_1"]
    )
    credential = {
        "expires_at": 9999999999,
        "refresh_token": "test",
        "access_token": "old",
        "account_id": "stable",
    }
    with httpx.Client(
        transport=httpx.MockTransport(lambda _: httpx.Response(200, json={"access_token": "new"}))
    ) as http:
        assert oauth.renew(settings, http, "gmail", credential) is credential
        fresh = oauth.renew(settings, http, "gmail", credential, force=True)
        assert fresh["access_token"] == "new" and fresh["account_id"] == "stable"
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda _: httpx.Response(200, json={"access_token": "new", "scope": "openid"})
        )
    ) as http:
        from app.core.errors import Problem

        with pytest.raises(Problem, match="provider_expired"):
            oauth.renew(settings, http, "gmail", credential, force=True)


@pytest.mark.parametrize("origin", ["https://", "https://example.org/private", "https://*.example.org"])
def test_invalid_cors_origin(origin):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins=[origin])


def test_owner_scoped_literal_inbox_search(demo):
    client, *_ = demo
    route = "/api/v1/inbox"
    assert client.get(route, headers=ALICE, params={"q": "Graphs and Trees"}).json()["items"]
    assert client.get(route, headers=ALICE, params={"q": "%"}).json()["items"] == []
    assert client.get(route, headers=ALICE, params={"q": "x" * 151}).status_code == 422


def test_attendance_projection_is_owned_and_non_mutating(demo):
    client, *_ = demo
    course = client.get("/api/v1/courses", headers=ALICE).json()["items"][0]["id"]
    endpoint = f"/api/v1/attendance/{course}"
    scenario = client.post(
        endpoint + "/simulations", headers=ALICE, json={"additional_attended": 2, "additional_missed": 1}
    )
    assert scenario.status_code == 200
    assert scenario.json()["classification"] == "hypothetical"
    assert scenario.json()["projected"]["denominator"] == 4
    assert client.get(endpoint, headers=ALICE).json()["metrics"]["denominator"] == 1
    assert (
        client.post(
            endpoint + "/simulations", headers={"Authorization": "Bearer demo-bob"}, json={}
        ).status_code
        == 404
    )
    assert (
        client.post(endpoint + "/simulations", headers=ALICE, json={"additional_missed": 24}).status_code
        == 422
    )


def test_assisted_import_preview_mapping_duplicate_and_conflict(demo):
    from pathlib import Path

    client, *_ = demo
    prefix = "/api/v1/connections/rds3"
    course = client.get("/api/v1/courses", headers=ALICE).json()["items"][0]["id"]
    content = Path("frontend/public/templates/authorized-example.csv").read_text()
    request = {"content": content, "format": "csv"}
    first = client.post(prefix + "/import-previews", headers=ALICE, json=request)
    assert first.status_code == 200, first.text
    assert first.json()["payload"] is None and first.json()["rows"][0]["state"] == "mapping_required"
    request["mappings"] = [{"source_code": "DEMO101", "source_term": "Example term", "course_id": course}]
    second = client.post(prefix + "/import-previews", headers=ALICE, json=request)
    assert second.status_code == 200, second.text
    ready = second.json()
    assert [row["state"] for row in ready["rows"]] == ["ready", "ready", "ready"]
    assert "term" in ready["rows"][0]["target"]
    assert client.post(prefix + "/imports", headers=ALICE, json=ready["payload"]).status_code == 200
    repeated = client.post(prefix + "/import-previews", headers=ALICE, json=request).json()
    assert [row["state"] for row in repeated["rows"]] == ["duplicate", "duplicate", "duplicate"]
    request["content"] = content.replace("2024-10-15", "2024-10-16")
    conflict = client.post(prefix + "/import-previews", headers=ALICE, json=request).json()
    assert conflict["payload"] is None and conflict["rows"][0]["state"] == "conflict"
    ready["payload"]["attendance"][0]["session"]["day"] = "2024-10-16"
    assert client.post(prefix + "/imports", headers=ALICE, json=ready["payload"]).status_code == 409
    denied = client.post(
        prefix + "/import-previews", headers={"Authorization": "Bearer demo-bob"}, json=request
    )
    assert denied.status_code == 404


def test_production_requires_verified_database_tls():
    from cryptography.fernet import Fernet

    options = dict(
        environment="production",
        database_url="postgresql://nsu_api@example.org/db",
        api_public_url="https://api.example.org",
        oauth_return_url="https://app.example.org/integrations/callback",
        cors_origins=["https://app.example.org"],
        supabase_url="https://project.supabase.co",
        credential_keys=[Fernet.generate_key().decode()],
    )
    with pytest.raises(ValidationError, match="verify-full"):
        Settings(_env_file=None, **options)
    options["database_url"] += "?sslmode=verify-full"
    cfg = Settings(_env_file=None, **options)
    assert not cfg.demo_auth and cfg.canvas_base_url == "https://northsouth.instructure.com"


def test_invalid_settings_do_not_render_secret_values():
    secret = "fictional-do-not-print-this-key"
    with pytest.raises(ValidationError) as result:
        Settings(_env_file=None, environment="production", demo_auth=True, gemini_api_key=secret)
    assert secret not in str(result.value)
