import base64
import hashlib
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, File, Form, Request, UploadFile
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import Field

from app.academic.calculations import attendance_from_counts, gpa_scenario
from app.academic.models import (
    AttendanceMetrics,
    GPAScale,
    GPAView,
    GradeMetrics,
    OutlineInput,
    PolicyDraft,
    PolicyReview,
    PolicyView,
    Simulation,
)
from app.academic.service import attendance_view, draft, grade_view, policy_for, policy_view, review_policy
from app.api.dependencies import DB, Paging
from app.core.config import DHAKA
from app.core.errors import Problem
from app.core.models import (
    Assessment,
    Attendance,
    Course,
    CourseInput,
    History,
    HistoryOverview,
    Mapping,
    Material,
    Message,
    Model,
    Page,
    PublishedGrade,
    Record,
    Result,
    Summary,
    Term,
    TermInput,
    Text,
    record,
)
from app.database.store import Table
from app.integrations.rds3.imports import (
    BulkImport,
    ImportPreview,
    PreviewInput,
    ensure_import_identity,
    preview,
)
from app.integrations.service import connection
from app.jobs.queue import Accepted, ai_enqueue

router = APIRouter()


class MappingConfirm(Model):
    course_id: UUID
    confirmed: Literal[True]


class LinkedResult(Record[Result]):
    assessment_id: UUID | None


class Workspace(Model):
    course: Course
    mappings: list[Mapping]
    materials: Page[Record[Material]]
    assessments: Page[Record[Assessment]]
    notices: Page[Record[Message]]
    results: Page[LinkedResult]


class AttendanceView(Model):
    sessions: Page[Record[Attendance]]
    source_summaries: list[Record[Summary]]
    metrics: AttendanceMetrics


class AttendanceScenario(Model):
    additional_attended: int = Field(default=0, ge=0, le=500)
    additional_missed: int = Field(default=0, ge=0, le=500)


class AttendanceProjection(Model):
    classification: Literal["hypothetical"] = "hypothetical"
    baseline: AttendanceMetrics
    projected: AttendanceMetrics


class CategoryInput(Model):
    category: Text | None


class ImportResult(Model):
    attendance: int
    history: int
    overviews: int
    source: Literal["import"] = "import"


class HistoryView(Model):
    courses: Page[Record[History]]
    term_and_cumulative: Page[Record[HistoryOverview]]
    published_course_grades: Page[Record[PublishedGrade]]


class GPAScenario(Model):
    rules: GPAScale
    target_term: Text
    proposed: list[History] = Field(default_factory=list, max_length=100)


def _project(row, klass):
    return klass.model_validate({key: row[key] for key in klass.model_fields})


def _page_records(store, table, klass, paging, filters=(), params=(), recent=False):
    return paging.page(
        [
            record(row, klass)
            for row in store.records(
                table,
                filters=filters,
                params=params,
                recent=recent,
                limit=paging.limit + 1,
                offset=paging.offset,
            )
        ]
    )


def _course_values(payload):
    return (payload.term_id, payload.code, payload.title, payload.section, Jsonb(payload.topics))


@router.get("/terms", tags=["Courses"])
def terms(store: DB, paging: Paging) -> Page[Term]:
    store.profile()
    return paging.page(
        [
            _project(row, Term)
            for row in store.all(
                """SELECT * FROM nsu.terms
      WHERE owner_id=%s ORDER BY starts_on DESC NULLS LAST,label,id LIMIT %s OFFSET %s""",
                (store.owner, *paging.args),
            )
        ]
    )


@router.post("/terms", status_code=201, tags=["Courses"])
def add_term(payload: TermInput, store: DB) -> Term:
    store.profile()
    return _project(
        store.one(
            """INSERT INTO nsu.terms(owner_id,label,starts_on,ends_on)
      VALUES (%s,%s,%s,%s) RETURNING *""",
            (store.owner, payload.label, payload.starts_on, payload.ends_on),
        ),
        Term,
    )


@router.put("/terms/{term_id}", tags=["Courses"])
def edit_term(term_id: UUID, payload: TermInput, store: DB) -> Term:
    return _project(
        store.one(
            """UPDATE nsu.terms SET label=%s,starts_on=%s,ends_on=%s
      WHERE owner_id=%s AND id=%s RETURNING *""",
            (payload.label, payload.starts_on, payload.ends_on, store.owner, term_id),
            required=True,
        ),
        Term,
    )


@router.get("/courses", tags=["Courses"])
def courses(store: DB, paging: Paging, term_id: UUID | None = None) -> Page[Course]:
    store.profile()
    return paging.page(
        [
            _project(row, Course)
            for row in store.all(
                """SELECT * FROM nsu.courses
      WHERE owner_id=%s AND (%s::uuid IS NULL OR term_id=%s) ORDER BY code,id LIMIT %s OFFSET %s""",
                (store.owner, term_id, term_id, *paging.args),
            )
        ]
    )


@router.post("/courses", status_code=201, tags=["Courses"])
def add_course(payload: CourseInput, store: DB) -> Course:
    store.one(
        "SELECT id FROM nsu.terms WHERE owner_id=%s AND id=%s", (store.owner, payload.term_id), required=True
    )
    return _project(
        store.one(
            """INSERT INTO nsu.courses(owner_id,term_id,code,title,section,topics)
      VALUES (%s,%s,%s,%s,%s,%s) RETURNING *""",
            (store.owner, *_course_values(payload)),
        ),
        Course,
    )


@router.put("/courses/{course_id}", tags=["Courses"])
def edit_course(course_id: UUID, payload: CourseInput, store: DB) -> Course:
    store.one(
        "SELECT id FROM nsu.terms WHERE owner_id=%s AND id=%s", (store.owner, payload.term_id), required=True
    )
    return _project(
        store.one(
            """UPDATE nsu.courses SET term_id=%s,code=%s,title=%s,section=%s,topics=%s
      WHERE owner_id=%s AND id=%s RETURNING *""",
            (*_course_values(payload), store.owner, course_id),
            required=True,
        ),
        Course,
    )


@router.get("/courses/{course_id}", tags=["Courses"])
def course(course_id: UUID, store: DB) -> Course:
    return _project(store.course(course_id), Course)


@router.get("/courses/{course_id}/workspace", tags=["Courses"])
def workspace(course_id: UUID, store: DB, paging: Paging) -> Workspace:
    def part(table, schema):
        if table is Table.ASSESSMENTS:
            rows = store.records(
                table,
                filters=["t.course_id=%s"],
                params=[course_id],
                limit=paging.limit + 1,
                offset=paging.offset,
                recent=True,
            )
            for row in rows:
                if row["category_override"] is not None:
                    row["data"]["category"] = row["category_override"]
            return paging.page([record(row, schema) for row in rows])
        return _page_records(store, table, schema, paging, ["t.course_id=%s"], [course_id], recent=True)

    return Workspace(
        course=_project(store.course(course_id), Course),
        mappings=[
            _project(row, Mapping)
            for row in store.all(
                """SELECT * FROM nsu.course_mappings
          WHERE owner_id=%s AND course_id=%s ORDER BY created_at LIMIT 100""",
                (store.owner, course_id),
            )
        ],
        materials=part(Table.MATERIALS, Material),
        assessments=part(Table.ASSESSMENTS, Assessment),
        notices=part(Table.MESSAGES, Message),
        results=paging.page(
            [
                LinkedResult(**record(row, Result).model_dump(), assessment_id=row["assessment_id"])
                for row in store.records(
                    Table.RESULTS,
                    filters=["t.course_id=%s"],
                    params=[course_id],
                    limit=paging.limit + 1,
                    offset=paging.offset,
                    recent=True,
                )
            ]
        ),
    )


@router.put("/courses/mappings/{mapping_id}/confirm", tags=["Courses"])
def confirm_mapping(mapping_id: UUID, payload: MappingConfirm, store: DB) -> Mapping:
    store.profile(lock=True)
    store.course(payload.course_id, lock=True)
    row = store.one(
        """UPDATE nsu.course_mappings SET course_id=%s,mapping_confirmed=true
      WHERE owner_id=%s AND id=%s RETURNING *""",
        (payload.course_id, store.owner, mapping_id),
        required=True,
    )
    for table in (
        Table.MESSAGES,
        Table.MATERIALS,
        Table.ASSESSMENTS,
        Table.RESULTS,
        Table.SUMMARIES,
        Table.COURSE_GRADES,
        Table.EVENTS,
    ):
        store.run(
            sql.SQL("""UPDATE nsu.{} SET course_id=%s,updated_at=now() WHERE owner_id=%s
          AND connection_id=%s AND (external_course_key=%s OR (%s='attendance_summaries' AND source_id=%s))""").format(
                sql.Identifier(table.value)
            ),
            (
                payload.course_id,
                store.owner,
                row["connection_id"],
                row["source_id"],
                table.value,
                row["source_id"],
            ),
        )
    store.run(
        """UPDATE nsu.notifications n SET course_id=e.course_id FROM nsu.events e
        WHERE n.owner_id=%s AND e.owner_id=n.owner_id AND n.event_id=e.id
        AND e.connection_id=%s AND e.external_course_key=%s""",
        (store.owner, row["connection_id"], row["source_id"]),
    )
    store.audit("course_mapping.confirmed", mapping_id)
    return _project(row, Mapping)


@router.post("/courses/{course_id}/assessments", status_code=201, tags=["Grades"])
def create_assessment(course_id: UUID, payload: Assessment, store: DB) -> Record[Assessment]:
    from app.core.models import Event
    from app.notifications.service import reconcile

    settings = store.profile(lock=True)
    store.course(course_id)
    row = store.save(
        Table.ASSESSMENTS, payload.model_dump(mode="json"), course_id=course_id, occurred_on=payload.due_date
    )
    if payload.due_date:
        event = Event(title=payload.title, kind="deadline", day=payload.due_date, starts_at=payload.due_at)
        saved = store.save(
            Table.EVENTS,
            event.model_dump(mode="json"),
            course_id=course_id,
            occurred_on=event.day,
            source_id=str(row["id"]),
        )
        from app.core.models import Preferences

        reconcile(store, saved, "calendar", Preferences.model_validate(settings["settings"]))
    return record(row, Assessment)


@router.put("/grades/assessments/{assessment_id}/category", tags=["Grades"])
def set_category(assessment_id: UUID, payload: CategoryInput, store: DB) -> Record[Assessment]:
    row = store.record(Table.ASSESSMENTS, assessment_id, lock=True)
    store.run(
        "UPDATE nsu.assessments SET category_override=%s,updated_at=now() WHERE owner_id=%s AND id=%s",
        (payload.category, store.owner, assessment_id),
    )
    row["data"]["category"] = payload.category or row["data"].get("category")
    return record(row, Assessment)


@router.put("/grades/assessments/{assessment_id}/result", tags=["Grades"])
def set_result(assessment_id: UUID, payload: Result, store: DB) -> Record[Result]:
    assessor = store.record(Table.ASSESSMENTS, assessment_id, lock=True)
    if assessor["source"] != "manual":
        raise Problem(409, "source_record_read_only")
    assessment = Assessment.model_validate(assessor["data"])
    if payload.classification != "student_reported" or (
        payload.score is not None and (assessment.maximum is None or payload.score > assessment.maximum)
    ):
        raise Problem(422, "invalid_manual_result")
    existing = store.one(
        "SELECT * FROM nsu.results WHERE owner_id=%s AND assessment_id=%s FOR UPDATE",
        (store.owner, assessment_id),
    )
    if existing and existing["source"] != "manual":
        raise Problem(409, "source_record_read_only")
    if existing:
        row = store.change(
            Table.RESULTS, existing["id"], payload.model_dump(mode="json"), course_id=assessor["course_id"]
        )
    else:
        row = store.save(
            Table.RESULTS,
            payload.model_dump(mode="json"),
            course_id=assessor["course_id"],
            assessment_id=assessment_id,
        )
    return record(row, Result)


@router.get("/policies", tags=["Policies"])
def policies(course_id: UUID, store: DB, paging: Paging) -> Page[PolicyView]:
    store.course(course_id)
    return paging.page(
        [
            policy_view(row)
            for row in store.all(
                """SELECT * FROM nsu.policies
      WHERE owner_id=%s AND course_id=%s ORDER BY version DESC LIMIT %s OFFSET %s""",
                (store.owner, course_id, *paging.args),
            )
        ]
    )


@router.post("/policies", status_code=201, tags=["Policies"])
def manual_policy(payload: PolicyDraft, store: DB) -> PolicyView:
    return draft(store, payload.course_id, payload.policy)


@router.get("/policies/{policy_id}", tags=["Policies"])
def policy(policy_id: UUID, store: DB) -> PolicyView:
    return policy_view(
        store.one(
            "SELECT * FROM nsu.policies WHERE owner_id=%s AND id=%s", (store.owner, policy_id), required=True
        )
    )


@router.post("/policies/{policy_id}/review", tags=["Policies"])
def review(policy_id: UUID, payload: PolicyReview, store: DB) -> PolicyView:
    return review_policy(store, policy_id, payload)


def _queue_outline(store, settings, course_id, raw, format_name):
    store.course(course_id)
    digest = hashlib.sha256(raw).hexdigest()
    return ai_enqueue(
        store,
        settings,
        "outline",
        f"outline:{course_id}:{digest}",
        {
            "course_id": str(course_id),
            "content": base64.b64encode(raw).decode("ascii"),
            "format": format_name,
        },
    )


@router.post("/policies/outline/text", status_code=202, tags=["Policies"])
def outline_text(payload: OutlineInput, request: Request, store: DB) -> Accepted:
    raw = payload.text.encode()
    if len(raw) > request.app.state.settings.upload_limit or not payload.text.strip():
        raise Problem(422, "invalid_outline_text")
    return _queue_outline(store, request.app.state.settings, payload.course_id, raw, "text")


@router.post("/policies/outline/upload", status_code=202, tags=["Policies"])
def outline_file(
    course_id: Annotated[UUID, Form()], file: Annotated[UploadFile, File()], request: Request, store: DB
) -> Accepted:
    settings = request.app.state.settings
    raw = file.file.read(settings.upload_limit + 1)
    if len(raw) > settings.upload_limit:
        raise Problem(413, "outline_too_large")
    extension = (file.filename or "").lower()
    if file.content_type == "application/pdf" and extension.endswith(".pdf") and raw.startswith(b"%PDF-"):
        return _queue_outline(store, settings, course_id, raw, "pdf")
    if file.content_type == "text/plain" and extension.endswith(".txt") and b"\x00" not in raw:
        try:
            if raw.decode("utf-8").strip():
                return _queue_outline(store, settings, course_id, raw, "text")
        except UnicodeDecodeError:
            pass
    raise Problem(415, "unsupported_outline_type")


@router.get("/attendance/{course_id}", tags=["Attendance"])
def attendance(course_id: UUID, store: DB, paging: Paging) -> AttendanceView:
    store.course(course_id)
    current = policy_for(store, course_id)
    sessions, summaries, metrics = attendance_view(store, course_id, current.policy if current else None)
    return AttendanceView(
        sessions=paging.page(sessions[paging.offset : paging.offset + paging.limit + 1]),
        source_summaries=summaries,
        metrics=metrics,
    )


@router.post("/attendance/{course_id}/simulations", tags=["Attendance"])
def attendance_simulation(course_id: UUID, payload: AttendanceScenario, store: DB) -> AttendanceProjection:
    store.course(course_id)
    active = policy_for(store, course_id)
    policy = active.policy if active else None
    _, _, baseline = attendance_view(store, course_id, policy)
    if baseline.planned_sessions is None or baseline.estimate_status == "unavailable":
        raise Problem(409, "verified_attendance_policy_required")
    total = payload.additional_attended + payload.additional_missed
    if baseline.denominator + baseline.unknown + total > baseline.planned_sessions:
        raise Problem(422, "attendance_future_session_limit")
    counts = {
        "attended": baseline.attended + payload.additional_attended,
        "missed": baseline.missed + payload.additional_missed,
        "unknown": baseline.unknown,
        "upcoming": max(0, baseline.upcoming - total),
    }
    return AttendanceProjection(baseline=baseline, projected=attendance_from_counts(counts, policy))


def _validate_session(payload):
    today = datetime.now(DHAKA).date()
    if payload.day > today and payload.status != "upcoming":
        raise Problem(422, "future_session_requires_upcoming_status")


@router.post("/attendance/{course_id}/sessions", status_code=201, tags=["Attendance"])
def manual_session(course_id: UUID, payload: Attendance, store: DB) -> Record[Attendance]:
    store.course(course_id)
    _validate_session(payload)
    fixed = payload.model_copy(update={"classification": "student_reported"})
    return record(
        store.save(
            Table.ATTENDANCE, fixed.model_dump(mode="json"), course_id=course_id, occurred_on=payload.day
        ),
        Attendance,
    )


@router.put("/attendance/sessions/{session_id}", tags=["Attendance"])
def correct_session(session_id: UUID, payload: Attendance, store: DB) -> Record[Attendance]:
    row = store.record(Table.ATTENDANCE, session_id, lock=True)
    _validate_session(payload)
    fixed = payload.model_copy(update={"classification": "student_reported"})
    if row["source"] == "manual":
        row = store.change(
            Table.ATTENDANCE,
            session_id,
            fixed.model_dump(mode="json"),
            payload.day,
            course_id=row["course_id"],
        )
    else:
        if row["occurred_on"] != payload.day:
            raise Problem(422, "imported_session_date_is_fixed")
        store.run(
            "UPDATE nsu.attendance_sessions SET correction=%s,updated_at=now() WHERE owner_id=%s AND id=%s",
            (Jsonb(fixed.model_dump(mode="json")), store.owner, session_id),
        )
        row["data"] = fixed.model_dump(mode="json")
    store.audit("attendance.corrected", session_id)
    return record(row, Attendance)


@router.post("/connections/rds3/import-previews", tags=["Attendance", "Analytics"])
def preview_rds3(payload: PreviewInput, store: DB) -> ImportPreview:
    return preview(store, payload)


@router.post("/connections/rds3/imports", tags=["Attendance", "Analytics"])
def import_rds3(payload: BulkImport, store: DB) -> ImportResult:
    store.profile(lock=True)
    row = connection(store, "rds3", lock=True)
    if row["state"] == "disconnected":
        raise Problem(409, "sync_connection_unavailable")
    for item in payload.attendance:
        store.course(item.course_id)
        _validate_session(item.session)
        data = item.session.model_copy(update={"classification": "authorized_import"})
        ensure_import_identity(store, Table.ATTENDANCE, row["id"], item.external_id, item.course_id, data.day)
        store.save(
            Table.ATTENDANCE,
            data.model_dump(mode="json"),
            connection_id=row["id"],
            source="import",
            course_id=item.course_id,
            source_id="import:" + item.external_id,
            occurred_on=data.day,
        )
    for item in payload.history:
        if item.course_id:
            store.course(item.course_id)
        data = item.result.model_copy(update={"classification": "authorized_import"})
        ensure_import_identity(
            store, Table.HISTORY, row["id"], item.external_id, item.course_id, data.completed_on
        )
        store.save(
            Table.HISTORY,
            data.model_dump(mode="json"),
            connection_id=row["id"],
            source="import",
            course_id=item.course_id,
            source_id="import:" + item.external_id,
            occurred_on=data.completed_on,
        )
    for item in payload.overviews:
        data = item.result.model_copy(update={"classification": "authorized_import"})
        ensure_import_identity(store, Table.HISTORY_OVERVIEWS, row["id"], item.external_id, None, data.as_of)
        store.save(
            Table.HISTORY_OVERVIEWS,
            data.model_dump(mode="json"),
            connection_id=row["id"],
            source="import",
            source_id="import:" + item.external_id,
            occurred_on=data.as_of,
        )
    if row["mode"] == "import":
        store.run(
            """UPDATE nsu.connections SET last_success=now(),state='connected',updated_at=now()
          WHERE owner_id=%s AND id=%s""",
            (store.owner, row["id"]),
        )
    store.audit("rds3.imported", row["id"])
    return ImportResult(
        attendance=len(payload.attendance), history=len(payload.history), overviews=len(payload.overviews)
    )


@router.get("/grades/{course_id}", tags=["Grades"])
def grades(course_id: UUID, store: DB) -> GradeMetrics:
    return grade_view(store, course_id)


@router.post("/grades/{course_id}/simulations", tags=["Grades"])
def simulate(course_id: UUID, payload: Simulation, store: DB) -> GradeMetrics:
    return grade_view(store, course_id, payload)


@router.get("/analytics/history", tags=["Analytics"])
def history(store: DB, paging: Paging) -> HistoryView:
    store.profile()
    return HistoryView(
        courses=_page_records(store, Table.HISTORY, History, paging, recent=True),
        published_course_grades=_page_records(
            store, Table.COURSE_GRADES, PublishedGrade, paging, recent=True
        ),
        term_and_cumulative=_page_records(
            store, Table.HISTORY_OVERVIEWS, HistoryOverview, paging, recent=True
        ),
    )


@router.post("/analytics/history", status_code=201, tags=["Analytics"])
def add_history(payload: History, store: DB, course_id: UUID | None = None) -> Record[History]:
    store.profile()
    if course_id:
        store.course(course_id)
    data = payload.model_copy(update={"classification": "student_reported"})
    return record(
        store.save(
            Table.HISTORY, data.model_dump(mode="json"), course_id=course_id, occurred_on=data.completed_on
        ),
        History,
    )


@router.post("/analytics/gpa-scenarios", tags=["Analytics"])
def gpa(payload: GPAScenario, store: DB) -> GPAView:
    store.profile()
    rows = store.records(Table.HISTORY, limit=3001)
    if len(rows) > 3000:
        raise Problem(409, "academic_record_limit")
    return gpa_scenario(
        [History.model_validate(row["data"]) for row in rows],
        payload.proposed,
        payload.rules,
        payload.target_term,
    )
