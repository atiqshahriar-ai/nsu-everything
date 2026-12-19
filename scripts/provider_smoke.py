"""Opt-in integration smoke checks. Reports contain stages, counts and error categories."""

import argparse
import json
import os
from time import monotonic, sleep
from urllib.parse import urlsplit

import httpx
from app.ai.provider import Gemini
from app.ai.workflows import SCHEMAS
from app.core.config import Settings
from app.core.errors import Problem, Retryable
from app.integrations.canvas import Canvas
from app.integrations.rds3.adapter import LoopbackRDS3
from pydantic import ValidationError

API_PROVIDERS = {"supabase", "gmail", "classroom", "canvas-oauth"}
GEMINI_CASES = {
    "inbox": {
        "title": "Fictional systems deadline",
        "body": "The fictional lab is due on 2028-04-10. Submit the graph exercise.",
        "courses": [],
        "course_id": None,
    },
    "outline": {
        "pages": ["Quiz: 100% (1 assessment)\nGrade A: 90%\nGrade F: 0%"],
    },
    "planner": {
        "goal": "Review Routing for a fictional exam",
        "availability": [{"day": "2028-04-05", "minutes": 45}],
        "courses": [
            {
                "id": "10000000-0000-4000-8000-000000000321",
                "code": "FIC101",
                "topics": ["Routing"],
                "deadlines": ["2028-04-07"],
                "completed_topics": [],
            }
        ],
    },
}


def report(provider, status, **fields):
    print(json.dumps({"provider": provider, "status": status, **fields}, sort_keys=True))


def api_provider(provider, http):
    origin = os.environ.get("NSU_SMOKE_API_ORIGIN", "http://127.0.0.1:5310").rstrip("/")
    uri = urlsplit(origin)
    if (
        uri.username is not None
        or uri.path
        or uri.query
        or uri.fragment
        or not uri.hostname
        or (
            uri.scheme != "https" and (uri.scheme != "http" or uri.hostname not in {"localhost", "127.0.0.1"})
        )
    ):
        raise Problem(422, "smoke_api_origin_invalid")
    first = os.getenv("NSU_SMOKE_ACCESS_TOKEN")
    if not first or first.startswith("demo-"):
        raise Problem(503, "live_supabase_token_required")

    def request(path, *, method="GET", token=first):
        return http.request(method, origin + "/api/v1" + path, headers={"Authorization": "Bearer " + token})

    subject = request("/me")
    if subject.status_code != 200:
        raise Problem(subject.status_code, "profile_unavailable")
    if provider == "supabase":
        second = os.getenv("NSU_SMOKE_SECOND_TOKEN")
        if not second or second.startswith("demo-"):
            raise Problem(503, "second_live_supabase_token_required")
        other = request("/me", token=second)
        if other.status_code != 200 or other.json()["id"] == subject.json()["id"]:
            raise Problem(409, "distinct_onboarded_accounts_required")
        courses = request("/courses")
        if courses.status_code != 200 or not courses.json()["items"]:
            raise Problem(409, "first_account_course_required")
        key = courses.json()["items"][0]["id"]
        denied = request(f"/courses/{key}", token=second)
        if denied.status_code != 404:
            raise Problem(409, "cross_user_isolation_failed")
        return {"tenant_isolation": True}
    name = "canvas" if provider == "canvas-oauth" else provider
    sources = request("/connections")
    if sources.status_code != 200:
        raise Problem(sources.status_code, "connection_status_unavailable")
    if not any(item["provider"] == name and item["mode"] == "live" for item in sources.json()):
        raise Problem(503, "approved_live_grant_required")
    started = request(f"/connections/{name}/refresh", method="POST")
    if started.status_code != 202:
        raise Problem(started.status_code, "refresh_rejected")
    path = "/sync/jobs/" + started.json()["job_id"]
    limit = monotonic() + 90
    while monotonic() < limit:
        result = request(path)
        if result.status_code != 200:
            raise Problem(result.status_code, "job_status_unavailable")
        job = result.json()
        if job["state"] == "succeeded":
            counts = job.get("result") or {}
            return {"records": counts.get("records"), "courses": counts.get("courses")}
        if job["state"] in {"failed", "cancelled"}:
            raise Problem(502, job.get("error_code") or "job_not_completed")
        sleep(2)
    raise Problem(503, "job_pending_after_smoke_budget")


def run(provider, settings, http):
    if provider in API_PROVIDERS:
        return "LIVE_VERIFIED", api_provider(provider, http)
    if provider == "canvas-pat":
        if (
            settings.environment == "production"
            or not settings.canvas_developer_pat
            or not settings.canvas_developer_ids
            or not settings.canvas_pat
            or not settings.canvas_base_url
        ):
            raise Problem(503, "allowlisted_permitted_developer_pat_required")
        connector = Canvas(http, settings.canvas_base_url, settings.canvas_term_id)
        token = settings.canvas_pat.get_secret_value()
        account = connector.current_user(token)
        batch = connector.fetch({"access_token": token, "account_id": account})
        return "LIVE_VERIFIED", {
            "identity_checked": True,
            "courses": len(batch.courses),
            "records": len(batch.items),
        }
    if provider == "gemini":
        if settings.ai_provider != "gemini" or not settings.gemini_api_key:
            raise Problem(503, "gemini_key_and_model_configuration_required")
        gemini = Gemini(settings)
        for kind, sample in GEMINI_CASES.items():
            gemini.generate(kind, sample, SCHEMAS[kind])
        return "LIVE_VERIFIED", {"workflow_count": len(GEMINI_CASES), "model": settings.gemini_model}
    if not settings.rds3_mock_port:
        raise Problem(503, "loopback_snapshot_service_required")
    snapshot = LoopbackRDS3(settings.rds3_mock_port).fetch({})
    return "MOCK_VERIFIED", {"courses": len(snapshot.courses), "records": len(snapshot.items)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("provider", choices=sorted(API_PROVIDERS | {"canvas-pat", "gemini", "rds3-mock"}))
    args = parser.parse_args()
    try:
        settings = Settings()
        with httpx.Client(timeout=8, follow_redirects=False) as http:
            status, fields = run(args.provider, settings, http)
        report(args.provider, status, **fields)
    except (Problem, Retryable) as error:
        report(
            args.provider,
            "BLOCKED" if isinstance(error, Problem) and error.status == 503 else "IMPLEMENTED_NOT_VERIFIED",
            error=error.code,
        )
        raise SystemExit(1) from None
    except (ValidationError, httpx.HTTPError, ValueError, KeyError, TypeError):
        report(args.provider, "IMPLEMENTED_NOT_VERIFIED", error="configuration_or_transport_error")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
