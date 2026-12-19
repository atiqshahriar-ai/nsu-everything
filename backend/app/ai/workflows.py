import base64
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Literal
from uuid import UUID

from pydantic import Field

from app.academic.models import Evidence, PolicyData
from app.academic.service import draft
from app.ai.provider import VERSION
from app.calendar.service import event_links
from app.core.errors import Problem
from app.core.models import Event, Message, Model, Preferences, Text, record
from app.database.store import Table
from app.notifications.service import reconcile
from app.planner.service import PlanDraft, PlanRequest, create_draft, facts


class InboxSuggestion(Model):
    summary: Text
    category: Literal["general", "deadline", "exam", "schedule", "material"]
    priority: Literal["low", "normal", "high"]
    course_id: UUID | None = None
    event: Event | None = None
    exam_topics: list[Text] = Field(default_factory=list, max_length=25)
    schedule_change: Text | None = None
    evidence: list[Evidence] = Field(min_length=1, max_length=15)
    uncertainty: list[Text] = Field(default_factory=list, max_length=20)


class CandidateData(Model):
    message_id: UUID
    suggestion: InboxSuggestion
    state: Literal["pending", "confirmed", "rejected"] = "pending"
    prompt_version: str
    engine: Literal["gemini", "synthetic"]
    conflicts: list[UUID] = Field(default_factory=list)
    potential_duplicates: list[UUID] = Field(default_factory=list)
    event_id: UUID | None = None


class CandidateReview(Model):
    action: Literal["confirm", "reject", "edit"]
    suggestion: InboxSuggestion | None = None
    create_event: bool = False
    allow_distinct_duplicate: bool = False


def consent(store, settings, *, lock=False):
    profile = store.profile(lock=lock)
    if settings.ai_provider == "disabled":
        raise Problem(503, "ai_unavailable")
    if settings.ai_provider == "gemini" and not Preferences.model_validate(profile["settings"]).ai_consent:
        raise Problem(403, "ai_consent_required")


def minimized(text):
    text = re.sub(r"[\w.+-]+@[\w.-]+\.[\w-]+", "[email]", text)
    text = re.sub(r"https?://[^\s<>\"']+", "[link]", text)
    return re.sub(r"(?i)(?:bearer\s+|api[_ -]?key\s*[:=]\s*)[a-z0-9._~+/-]{12,}", "[redacted]", text)


def revision(message_row):
    body = json.dumps(message_row["data"], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(body.encode()).hexdigest()


def _evidence_valid(evidence, pages):
    if evidence.page is None:
        return any(evidence.quote in page for page in pages)
    return evidence.page <= len(pages) and evidence.quote in pages[evidence.page - 1]


def _verify_inbox(suggestion, source, course_ids, *, student=False):
    if suggestion.course_id is not None and str(suggestion.course_id) not in course_ids:
        raise Problem(422 if student else 502, "ai_invalid_course_association")
    if not all(
        _evidence_valid(evidence, [source["title"] + "\n" + source["body"]])
        for evidence in suggestion.evidence
    ):
        raise Problem(422 if student else 502, "ai_invalid_evidence")
    if suggestion.event and suggestion.event.classification != "confirmed":
        raise Problem(422, "ai_event_cannot_be_official")


def prepare(store, job):
    payload = job["payload"]
    if job["kind"] == "inbox":
        row = store.record(Table.MESSAGES, UUID(payload["message_id"]))
        if revision(row) != payload["revision"]:
            raise Problem(409, "message_changed")
        message = Message.model_validate(row["data"])
        courses = store.all(
            """SELECT id,code,title FROM nsu.courses WHERE owner_id=%s
            ORDER BY created_at DESC LIMIT 75""",
            (store.owner,),
        )
        return {
            "title": minimized(message.title),
            "body": minimized(message.body),
            "course_id": str(row["course_id"]) if row["course_id"] else None,
            "courses": [
                {
                    "id": str(course["id"]),
                    "code": minimized(course["code"]),
                    "title": minimized(course["title"]),
                }
                for course in courses
            ],
        }
    if job["kind"] == "planner":
        request = PlanRequest.model_validate(payload)
        courses, _ = facts(store, request)
        # Only scoped course facts and reported topics are sent.
        data = request.model_dump(mode="json", include={"goal", "availability"})
        data["goal"] = minimized(data["goal"])
        data["courses"] = courses
        return data
    store.course(UUID(payload["course_id"]))
    return None


def extract_outline(payload, upload_limit):
    raw = base64.b64decode(payload["content"], validate=True)
    if len(raw) > upload_limit:
        raise Problem(413, "outline_too_large")
    if payload["format"] == "text":
        pages = [raw.decode("utf-8")]
    else:
        try:
            parsed = subprocess.run(
                [sys.executable, "-m", "app.ai.pdf_extract"],
                input=raw,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                timeout=15,
                check=True,
                env={"PYTHONPATH": str(Path(__file__).resolve().parents[2]), "PYTHONUTF8": "1"},
            )
        except (subprocess.SubprocessError, OSError):
            raise Problem(422, "pdf_processing_limit") from None
        report = json.loads(parsed.stdout)
        if "error" in report:
            raise Problem(report["status"], report["error"])
        pages = report["pages"]
    if sum(len(page) for page in pages) > 35000:
        raise Problem(413, "outline_text_too_large")
    if not any(page.strip() for page in pages):
        raise Problem(422, "no_extractable_outline_text")
    return {"pages": [minimized(page) for page in pages]}, hashlib.sha256(raw).hexdigest()


SCHEMAS = {"inbox": InboxSuggestion, "outline": PolicyData, "planner": PlanDraft}


def apply(store, job, source, result, settings, digest=None):
    consent(store, settings, lock=True)
    kind = job["kind"]
    if kind == "outline":
        valid = [entry for entry in result.evidence if _evidence_valid(entry, source["pages"])]
        if not valid or len(valid) != len(result.evidence):
            warnings = [*result.uncertainty[:19], "Review missing or unverifiable source passages."]
            result = result.model_copy(update={"evidence": valid, "uncertainty": warnings})
        policy = draft(store, UUID(job["payload"]["course_id"]), result, digest, job["created_at"])
        return {"policy_id": str(policy.id), "prompt_version": VERSION[kind], "engine": settings.ai_provider}
    if kind == "planner":
        plan = create_draft(store, PlanRequest.model_validate(job["payload"]), result, "ai", VERSION[kind])
        return {"plan_id": str(plan.id), "prompt_version": VERSION[kind], "engine": settings.ai_provider}
    course_ids = {item["id"] for item in source["courses"]}
    if source["course_id"]:
        course_ids.add(source["course_id"])
    _verify_inbox(result, source, course_ids)
    if result.event and result.event.day.isoformat() not in source["body"]:
        result = result.model_copy(
            update={
                "uncertainty": [*result.uncertainty[:19], "Confirm the event date against the source."],
            }
        )
    message_id = UUID(job["payload"]["message_id"])
    row = store.record(Table.MESSAGES, message_id, lock=True)
    current = revision(row)
    if current != job["payload"]["revision"]:
        raise Problem(409, "message_changed")
    existing = store.one(
        """SELECT id FROM nsu.candidates WHERE owner_id=%s AND message_id=%s
        AND message_revision=%s""",
        (store.owner, message_id, current),
    )
    if existing:
        return {
            "candidate_id": str(existing["id"]),
            "prompt_version": VERSION[kind],
            "engine": settings.ai_provider,
        }
    conflicts, duplicates = event_links(store, result.event, result.course_id) if result.event else ([], [])
    candidate = CandidateData(
        message_id=message_id,
        suggestion=result,
        prompt_version=VERSION[kind],
        engine=settings.ai_provider,
        conflicts=conflicts,
        potential_duplicates=duplicates,
    )
    saved = store.save(
        Table.CANDIDATES,
        candidate.model_dump(mode="json"),
        course_id=result.course_id,
        occurred_on=result.event.day if result.event else row["occurred_on"],
        source="ai",
        connection_id=row["connection_id"],
        source_url=row["source_url"],
        message_id=message_id,
        message_revision=current,
    )
    return {"candidate_id": str(saved["id"]), "prompt_version": VERSION[kind], "engine": settings.ai_provider}


def review_candidate(store, candidate_id, payload):
    store.profile(lock=True)
    row = store.record(Table.CANDIDATES, candidate_id, lock=True)
    current = CandidateData.model_validate(row["data"])
    if current.state != "pending":
        raise Problem(409, "candidate_already_reviewed")
    if (payload.action == "edit" and not payload.suggestion) or (
        payload.action != "confirm" and payload.create_event
    ):
        raise Problem(422, "invalid_candidate_review")
    data = current.suggestion if payload.action == "reject" else payload.suggestion or current.suggestion
    state = {"edit": "pending", "confirm": "confirmed", "reject": "rejected"}[payload.action]
    event_id = None
    message = store.record(Table.MESSAGES, current.message_id)
    if payload.action != "reject":
        if payload.suggestion:
            if data.course_id:
                store.course(data.course_id)
            source = Message.model_validate(message["data"])
            _verify_inbox(
                data,
                {"body": minimized(source.body), "title": minimized(source.title)},
                {str(data.course_id)} if data.course_id else set(),
                student=True,
            )
        if revision(message) != row["message_revision"]:
            raise Problem(409, "message_changed")
    conflicts, duplicates = event_links(store, data.event, data.course_id) if data.event else ([], [])
    if payload.create_event:
        if data.event is None or data.uncertainty:
            raise Problem(422, "event_requires_clarification")
        if duplicates and not payload.allow_distinct_duplicate:
            raise Problem(409, "potential_duplicate_event")
        saved = store.save(
            Table.EVENTS,
            data.event.model_dump(mode="json"),
            course_id=data.course_id,
            occurred_on=data.event.day,
            source="ai",
            connection_id=message["connection_id"],
            source_url=message["source_url"],
            candidate_id=candidate_id,
        )
        event_id = saved["id"]
        reconcile(store, saved, "calendar")
    edited = current.model_copy(
        update={
            "state": state,
            "suggestion": data,
            "event_id": event_id,
            "conflicts": conflicts,
            "potential_duplicates": duplicates,
        }
    )
    changed = store.change(
        Table.CANDIDATES,
        candidate_id,
        edited.model_dump(mode="json"),
        data.event.day if data.event else row["occurred_on"],
        course_id=data.course_id,
    )
    store.audit(f"candidate.{payload.action}", candidate_id)
    return record(changed, CandidateData)
