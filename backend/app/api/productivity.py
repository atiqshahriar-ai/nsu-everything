import hashlib
import json
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request, Response
from psycopg.types.json import Jsonb

from app.academic.models import GradeMetrics
from app.academic.service import attendance_view, grade_view, policy_for
from app.ai.workflows import CandidateData, CandidateReview, review_candidate, revision
from app.api.academic import _page_records, _project
from app.api.dependencies import DB, Paging
from app.calendar.service import CalendarItem, calendar_item
from app.core.config import DHAKA
from app.core.errors import Problem
from app.core.models import (
    Course,
    Event,
    EventInput,
    Message,
    Model,
    Notification,
    Page,
    ReadInput,
    Record,
    TaskInput,
    TaskState,
    TaskView,
    Term,
    record,
)
from app.database.store import Table
from app.integrations.service import ConnectionView, connection_view
from app.jobs.queue import Accepted, ai_enqueue
from app.notifications.service import reconcile
from app.planner.service import (
    Activity,
    PlanDraft,
    PlanRequest,
    PlanReview,
    PlanView,
    create_draft,
    facts,
    review,
    task_progress,
    task_view,
    validate_plan,
    view,
)

router = APIRouter()


class InboxDetail(Model):
    message: Record[Message]
    current_candidate: Record[CandidateData] | None
    analysis_error: str | None


class AssociateCourse(Model):
    course_id: UUID | None


class ManualPlan(PlanRequest, PlanDraft):
    pass


class DashboardCourse(Model):
    course: Course
    attendance_percent: str | None
    attendance_denominator: int
    upcoming_sessions: int
    grades: GradeMetrics


class Dashboard(Model):
    term: Term | None
    available_terms: list[Term]
    courses: list[DashboardCourse]
    deadlines: list[Record[Event]]
    recent_notices: list[Record[Message]]
    tasks: list[TaskView]
    connections: list[ConnectionView]
    timezone: Literal["Asia/Dhaka", "UTC"]


def ranges(start, end, *, maximum=366):
    if start is not None and end is not None and (end < start or (end - start).days > maximum):
        raise Problem(422, "invalid_date_range")
    filters, params = [], []
    if start is not None:
        filters.append("t.occurred_on >= %s")
        params.append(start)
    if end is not None:
        filters.append("t.occurred_on <= %s")
        params.append(end)
    return filters, params


@router.get("/inbox", tags=["Inbox"])
def inbox(
    store: DB,
    paging: Paging,
    course_id: UUID | None = None,
    start: date | None = None,
    end: date | None = None,
    provider: Literal["gmail", "classroom", "canvas"] | None = None,
    category: Literal["general", "deadline", "exam", "schedule", "material"] | None = None,
    priority: Literal["low", "normal", "high"] | None = None,
    q: str | None = Query(default=None, max_length=150),
) -> Page[Record[Message]]:
    store.profile()
    filters, params = ranges(start, end)
    for condition, value in [("t.course_id=%s", course_id), ("c.provider=%s", provider)]:
        if value:
            filters.append(condition)
            params.append(value)
    if q and q.strip():
        filters.append(
            "(strpos(lower(t.data->>'title'),lower(%s))>0 OR strpos(lower(t.data->>'body'),lower(%s))>0)"
        )
        params.extend([q.strip(), q.strip()])
    if category or priority:
        for field, value in (("category", category), ("priority", priority)):
            if value:
                filters.append(f"""EXISTS(SELECT 1 FROM nsu.candidates candidate
                    WHERE candidate.owner_id=t.owner_id AND candidate.message_id=t.id
                    AND candidate.data->>'state'='confirmed'
                    AND candidate.data->'suggestion'->>'{field}'=%s)""")
                params.append(value)
    return _page_records(store, Table.MESSAGES, Message, paging, filters, params, recent=True)


@router.get("/inbox/{message_id}", tags=["Inbox"])
def inbox_detail(message_id: UUID, store: DB) -> InboxDetail:
    row = store.record(Table.MESSAGES, message_id)
    digest = revision(row)
    candidates = store.records(
        Table.CANDIDATES,
        filters=["t.message_id=%s", "t.message_revision=%s"],
        params=[message_id, digest],
        limit=1,
    )
    job = store.one(
        """SELECT error_code FROM nsu.jobs WHERE owner_id=%s AND dedupe_key=%s
        ORDER BY created_at DESC,id DESC LIMIT 1""",
        (store.owner, f"inbox:{message_id}:{digest}"),
    )
    return InboxDetail(
        message=record(row, Message),
        current_candidate=record(candidates[0], CandidateData) if candidates else None,
        analysis_error=job["error_code"] if job else None,
    )


@router.put("/inbox/{message_id}/course", tags=["Inbox"])
def associate_message(message_id: UUID, payload: AssociateCourse, store: DB) -> Record[Message]:
    row = store.record(Table.MESSAGES, message_id, lock=True)
    if payload.course_id:
        store.course(payload.course_id)
    if row["external_course_key"]:
        raise Problem(409, "source_course_mapping_required")
    store.run(
        """UPDATE nsu.messages SET course_id=%s,updated_at=now()
      WHERE owner_id=%s AND id=%s""",
        (payload.course_id, store.owner, message_id),
    )
    return record(store.record(Table.MESSAGES, message_id), Message)


@router.post("/inbox/{message_id}/analysis", status_code=202, tags=["Inbox"])
def analyze_message(message_id: UUID, request: Request, store: DB) -> Accepted:
    row = store.record(Table.MESSAGES, message_id)
    digest = revision(row)
    return ai_enqueue(
        store,
        request.app.state.settings,
        "inbox",
        f"inbox:{message_id}:{digest}",
        {"message_id": str(message_id), "revision": digest},
        connection_id=row["connection_id"],
    )


@router.get("/inbox/candidates/{candidate_id}", tags=["Inbox"])
def candidate(candidate_id: UUID, store: DB) -> Record[CandidateData]:
    return record(store.record(Table.CANDIDATES, candidate_id), CandidateData)


@router.post("/inbox/candidates/{candidate_id}/review", tags=["Inbox"])
def review_inbox(candidate_id: UUID, payload: CandidateReview, store: DB) -> Record[CandidateData]:
    return review_candidate(store, candidate_id, payload)


@router.get("/calendar", tags=["Calendar"])
def calendar(
    start: date, end: date, store: DB, paging: Paging, course_id: UUID | None = None
) -> Page[CalendarItem]:
    store.profile()
    ranges(start, end)
    filters = [
        "coalesce(((t.data->>'ends_at')::timestamptz AT TIME ZONE 'Asia/Dhaka')::date,t.occurred_on)>=%s",
        "t.occurred_on<=%s",
    ]
    params = [start, end]
    if course_id:
        store.course(course_id)
        filters.append("t.course_id=%s")
        params.append(course_id)
    rows = store.records(
        Table.EVENTS, filters=filters, params=params, limit=paging.limit + 1, offset=paging.offset
    )
    return paging.page([calendar_item(store, row) for row in rows])


@router.get("/calendar/{event_id}", tags=["Calendar"])
def event_detail(event_id: UUID, store: DB) -> CalendarItem:
    return calendar_item(store, store.record(Table.EVENTS, event_id))


def _student_event(payload, store):
    if payload.course_id:
        store.course(payload.course_id)
    if payload.event.classification != "confirmed":
        raise Problem(422, "invalid_event_classification")
    return payload.event


@router.post("/calendar", status_code=201, tags=["Calendar"])
def add_event(payload: EventInput, store: DB) -> CalendarItem:
    store.profile(lock=True)
    event = _student_event(payload, store)
    row = store.save(
        Table.EVENTS, event.model_dump(mode="json"), course_id=payload.course_id, occurred_on=event.day
    )
    reconcile(store, row, "calendar")
    return calendar_item(store, row)


@router.put("/calendar/{event_id}", tags=["Calendar"])
def edit_event(event_id: UUID, payload: EventInput, store: DB) -> CalendarItem:
    store.profile(lock=True)
    current = store.record(Table.EVENTS, event_id, lock=True)
    if current["source"] not in {"manual", "ai"}:
        raise Problem(409, "source_record_read_only")
    event = _student_event(payload, store)
    row = store.change(
        Table.EVENTS, event_id, event.model_dump(mode="json"), event.day, course_id=payload.course_id
    )
    reconcile(store, row, "calendar")
    return calendar_item(store, store.record(Table.EVENTS, event_id))


@router.delete("/calendar/{event_id}", status_code=204, tags=["Calendar"])
def delete_event(event_id: UUID, store: DB) -> Response:
    store.profile(lock=True)
    row = store.record(Table.EVENTS, event_id, lock=True)
    if row["source"] not in {"manual", "ai"}:
        raise Problem(409, "source_record_read_only")
    if row["candidate_id"]:
        store.run(
            """UPDATE nsu.candidates SET data=jsonb_set(data,'{event_id}','null'),updated_at=now()
            WHERE owner_id=%s AND id=%s""",
            (store.owner, row["candidate_id"]),
        )
    store.remove(Table.EVENTS, event_id)
    return Response(status_code=204)


@router.get("/study-plans", tags=["Planner"])
def list_plans(store: DB, paging: Paging) -> Page[PlanView]:
    store.profile()
    return paging.page(
        [
            view(row)
            for row in store.all(
                """SELECT * FROM nsu.study_plans WHERE owner_id=%s
      ORDER BY created_at DESC,id DESC LIMIT %s OFFSET %s""",
                (store.owner, *paging.args),
            )
        ]
    )


@router.get("/study-plans/{plan_id}", tags=["Planner"])
def get_plan(plan_id: UUID, store: DB) -> PlanView:
    return view(
        store.one(
            "SELECT * FROM nsu.study_plans WHERE owner_id=%s AND id=%s", (store.owner, plan_id), required=True
        )
    )


@router.post("/study-plans", status_code=201, tags=["Planner"])
def manual_plan(payload: ManualPlan, store: DB) -> PlanView:
    store.profile()
    request = PlanRequest.model_validate(payload.model_dump(include=set(PlanRequest.model_fields)))
    proposed = PlanDraft(tasks=payload.tasks, warnings=payload.warnings)
    return create_draft(store, request, proposed, "manual")


@router.post("/study-plans/generate", status_code=202, tags=["Planner"])
def generate_plan(payload: PlanRequest, request: Request, store: DB) -> Accepted:
    facts(store, payload)
    data = payload.model_dump(mode="json")
    digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return ai_enqueue(store, request.app.state.settings, "planner", f"planner:{digest}", data)


@router.post("/study-plans/{plan_id}/review", tags=["Planner"])
def review_plan(plan_id: UUID, payload: PlanReview, store: DB) -> PlanView:
    return review(store, plan_id, payload)


@router.get("/study-plans/{plan_id}/progress", tags=["Tasks"])
def progress(plan_id: UUID, store: DB) -> Activity:
    get_plan(plan_id, store)
    rows = store.records(Table.TASKS, filters=["t.plan_id=%s"], params=[plan_id], limit=2001)
    if len(rows) > 2000:
        raise Problem(409, "task_record_limit")
    return task_progress(rows)


@router.get("/tasks", tags=["Tasks"])
def tasks(
    store: DB,
    paging: Paging,
    course_id: UUID | None = None,
    plan_id: UUID | None = None,
    status: TaskState | None = None,
    overdue: bool = False,
    start: date | None = None,
    end: date | None = None,
) -> Page[TaskView]:
    store.profile()
    filters, params = ranges(start, end)
    for predicate, value in (
        ("t.course_id=%s", course_id),
        ("t.plan_id=%s", plan_id),
        ("t.data->>'state'=%s", status),
    ):
        if value is not None:
            filters.append(predicate)
            params.append(value)
    if overdue:
        filters.extend(["t.occurred_on < %s", "t.data->>'state'<>'completed'"])
        params.append(datetime.now(DHAKA).date())
    return paging.page(
        [
            task_view(row)
            for row in store.records(
                Table.TASKS, filters=filters, params=params, limit=paging.limit + 1, offset=paging.offset
            )
        ]
    )


@router.get("/tasks/{task_id}", tags=["Tasks"])
def get_task(task_id: UUID, store: DB) -> TaskView:
    return task_view(store.record(Table.TASKS, task_id))


def _task_context(store, payload, task_id=None, linked=None):
    if payload.course_id:
        store.course(payload.course_id)
    if payload.plan_id is None:
        return
    from app.planner.service import PlannedTask

    plan = get_plan(payload.plan_id, store)
    if plan.state != "active":
        raise Problem(409, "plan_not_active")
    if payload.course_id is None:
        raise Problem(422, "plan_task_course_required")
    if (
        linked is not None
        and linked["data"]["due_date"] == payload.task.due_date.isoformat()
        and (
            linked["data"]["duration_minutes"] == payload.task.duration_minutes
            and linked["course_id"] == payload.course_id
        )
    ):
        return
    rows = store.records(Table.TASKS, filters=["t.plan_id=%s"], params=[payload.plan_id], limit=2001)
    if len(rows) > 2000:
        raise Problem(409, "task_record_limit")
    others = [PlannedTask(**row["data"], course_id=row["course_id"]) for row in rows if row["id"] != task_id]
    courses = [{"id": str(course_id), "topics": []} for course_id in plan.data.course_ids]
    validate_plan(
        courses,
        plan.data,
        [
            *others,
            PlannedTask(
                **payload.task.model_dump(),
                course_id=payload.course_id,
            ),
        ],
        plan.data.deadlines,
        generated=False,
    )


@router.post("/tasks", status_code=201, tags=["Tasks"])
def add_task(payload: TaskInput, store: DB) -> TaskView:
    store.profile(lock=True)
    _task_context(store, payload)
    row = store.save(
        Table.TASKS,
        payload.task.model_dump(mode="json"),
        course_id=payload.course_id,
        occurred_on=payload.task.due_date,
        plan_id=payload.plan_id,
    )
    reconcile(store, row, "tasks")
    return task_view(row)


@router.put("/tasks/{task_id}", tags=["Tasks"])
def edit_task(task_id: UUID, payload: TaskInput, store: DB) -> TaskView:
    store.profile(lock=True)
    row = store.record(Table.TASKS, task_id, lock=True)
    if row["plan_id"] != payload.plan_id:
        raise Problem(422, "task_plan_is_fixed")
    _task_context(store, payload, task_id, row)
    saved = store.change(
        Table.TASKS,
        task_id,
        payload.task.model_dump(mode="json"),
        payload.task.due_date,
        course_id=payload.course_id,
    )
    reconcile(store, saved, "tasks")
    return task_view(saved)


@router.delete("/tasks/{task_id}", status_code=204, tags=["Tasks"])
def delete_task(task_id: UUID, store: DB) -> Response:
    store.profile(lock=True)
    store.record(Table.TASKS, task_id, lock=True)
    store.remove(Table.TASKS, task_id)
    return Response(status_code=204)


@router.get("/notifications", tags=["Notifications"])
def notifications(store: DB, paging: Paging, unread: bool = False) -> Page[Record[Notification]]:
    store.profile()
    filters = ["t.deliver_at<=now()"]
    if unread:
        filters.append("t.data->>'read'='false'")
    return _page_records(store, Table.NOTIFICATIONS, Notification, paging, filters, recent=True)


@router.patch("/notifications/{notification_id}", tags=["Notifications"])
def read_notification(notification_id: UUID, payload: ReadInput, store: DB) -> Record[Notification]:
    row = store.one(
        """UPDATE nsu.notifications SET data=jsonb_set(data,'{read}',%s),updated_at=now()
       WHERE owner_id=%s AND id=%s AND deliver_at<=now() RETURNING *""",
        (Jsonb(payload.read), store.owner, notification_id),
        required=True,
    )
    return record(row, Notification)


@router.get("/dashboard", tags=["Dashboard"])
def dashboard(
    store: DB, term_id: UUID | None = None, item_limit: int = Query(default=20, ge=1, le=100)
) -> Dashboard:
    from app.core.models import Preferences

    profile = store.profile()
    today = datetime.now(DHAKA).date()
    terms = store.all(
        """SELECT * FROM nsu.terms WHERE owner_id=%s
        ORDER BY starts_on DESC NULLS LAST,label LIMIT 100""",
        (store.owner,),
    )
    if term_id:
        selected = store.one(
            "SELECT * FROM nsu.terms WHERE owner_id=%s AND id=%s", (store.owner, term_id), required=True
        )
    else:
        current = [
            term
            for term in terms
            if term["starts_on"] and term["ends_on"] and term["starts_on"] <= today <= term["ends_on"]
        ]
        selected = current[0] if len(current) == 1 else None
    available = [_project(term, Term) for term in terms]
    selected_id = selected["id"] if selected else None
    all_courses = (
        store.all(
            """SELECT * FROM nsu.courses WHERE owner_id=%s AND term_id=%s
      ORDER BY code,id LIMIT 25""",
            (store.owner, selected_id),
        )
        if selected
        else []
    )
    cards = []
    for row in all_courses:
        current_policy = policy_for(store, row["id"])
        _, _, metrics = attendance_view(store, row["id"], current_policy.policy if current_policy else None)
        grades = grade_view(store, row["id"])
        cards.append(
            DashboardCourse(
                course=_project(row, Course),
                attendance_percent=str(metrics.percentage) if metrics.percentage is not None else None,
                attendance_denominator=metrics.denominator,
                upcoming_sessions=metrics.upcoming,
                grades=grades.model_copy(update={"contributions": []}),
            )
        )
    term_filter = [
        "(t.course_id IS NULL OR EXISTS(SELECT 1 FROM nsu.courses sc "
        "WHERE sc.owner_id=t.owner_id AND sc.id=t.course_id AND sc.term_id=%s))"
    ]
    events = store.records(
        Table.EVENTS,
        filters=[*term_filter, "t.occurred_on>=%s", "t.data->>'kind' IN ('deadline','exam')"],
        params=[selected_id, today],
        limit=item_limit,
    )
    messages = store.records(
        Table.MESSAGES, filters=term_filter, params=[selected_id], limit=item_limit, recent=True
    )
    work = store.records(
        Table.TASKS,
        filters=[
            *term_filter,
            "t.data->>'state'<>'completed'",
            "(t.plan_id IS NULL OR EXISTS(SELECT 1 FROM nsu.study_plans p WHERE p.owner_id=t.owner_id "
            "AND p.id=t.plan_id AND p.state='active'))",
        ],
        params=[selected_id],
        limit=item_limit,
    )
    return Dashboard(
        term=_project(selected, Term) if selected else None,
        available_terms=available,
        courses=cards,
        deadlines=[record(row, Event) for row in events],
        recent_notices=[record(row, Message) for row in messages],
        tasks=[task_view(row) for row in work],
        timezone=Preferences.model_validate(profile["settings"]).timezone,
        connections=[
            connection_view(row)
            for row in store.all(
                "SELECT * FROM nsu.connections WHERE owner_id=%s ORDER BY provider", (store.owner,)
            )
        ],
    )
