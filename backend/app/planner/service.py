from collections import Counter
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import Field

from app.core.config import DHAKA
from app.core.errors import Problem
from app.core.models import Model, Task, TaskView, Text, record
from app.database.store import Table
from app.notifications.service import reconcile


class Availability(Model):
    day: date
    minutes: int = Field(ge=5, le=720)


class PlanRequest(Model):
    course_ids: list[UUID] = Field(min_length=1, max_length=15)
    availability: list[Availability] = Field(min_length=1, max_length=31)
    goal: Text


class PlannedTask(Task):
    course_id: UUID


class PlanDraft(Model):
    tasks: list[PlannedTask] = Field(max_length=60)
    warnings: list[Text] = Field(default_factory=list, max_length=20)


class PlanData(PlanRequest, PlanDraft):
    origin: Literal["ai", "manual"]
    deadlines: dict[UUID, date] = Field(default_factory=dict)
    prompt_version: str | None = None


class PlanView(Model):
    id: UUID
    state: Literal["draft", "active", "archived", "rejected"]
    data: PlanData
    updated_at: datetime


class PlanReview(Model):
    action: Literal["edit", "accept", "reject"]
    tasks: list[PlannedTask] | None = Field(default=None, max_length=60)
    replace_active: bool = False


class Activity(Model):
    completed: int
    total: int
    tracked_minutes: int
    completed_minutes: int
    overdue: int
    metric: Literal["student_reported_activity"] = "student_reported_activity"


def task_view(row):
    item = record(row, Task)
    return TaskView(
        **item.model_dump(),
        plan_id=row["plan_id"],
        overdue=item.data.state != "completed" and item.data.due_date < datetime.now(DHAKA).date(),
    )


def task_progress(rows):
    tasks = [task_view(row) for row in rows]
    complete = [task for task in tasks if task.data.state == "completed"]
    return Activity(
        completed=len(complete),
        total=len(tasks),
        tracked_minutes=sum(x.data.duration_minutes for x in tasks),
        completed_minutes=sum(x.data.duration_minutes for x in complete),
        overdue=sum(task.overdue for task in tasks),
    )


def facts(store, request):
    if len(set(request.course_ids)) != len(request.course_ids):
        raise Problem(422, "duplicate_course")
    today = datetime.now(DHAKA).date()
    days = {entry.day: entry.minutes for entry in request.availability}
    if len(days) != len(request.availability) or any(day < today or (day - today).days > 90 for day in days):
        raise Problem(422, "invalid_availability")
    deadlines = {}
    courses = []
    for course_id in request.course_ids:
        course = store.course(course_id)
        events = store.records(
            Table.EVENTS,
            filters=["t.course_id=%s", "t.occurred_on>=%s", "t.data->>'kind' IN ('exam','deadline')"],
            params=[course_id, today],
            limit=20,
        )
        if events:
            deadlines[course_id] = events[0]["occurred_on"]
        completed = store.records(
            Table.TASKS,
            filters=["t.course_id=%s", "t.data->>'state'='completed'"],
            params=[course_id],
            limit=30,
            recent=True,
        )
        courses.append(
            {
                "id": str(course_id),
                "code": course["code"],
                "topics": course["topics"],
                "deadlines": [str(event["occurred_on"]) for event in events],
                "completed_topics": [
                    row["data"].get("topic") for row in completed if row["data"].get("topic")
                ],
            }
        )
    return courses, deadlines


def validate_plan(courses, request, tasks, deadlines, *, generated):
    topics = {UUID(course["id"]): set(course["topics"]) for course in courses}
    available = {entry.day: entry.minutes for entry in request.availability}
    usage = Counter()
    for task in tasks:
        if task.course_id not in topics:
            raise Problem(422, "plan_course_out_of_scope")
        if generated and (task.topic not in topics[task.course_id] or task.state != "pending"):
            raise Problem(422, "unverified_plan_topic")
        if task.course_id in deadlines and task.due_date > deadlines[task.course_id]:
            raise Problem(422, "task_past_course_deadline")
        usage[task.due_date] += task.duration_minutes
    if any(minutes > available.get(day, 0) for day, minutes in usage.items()):
        raise Problem(422, "plan_exceeds_availability")


def create_draft(store, request, proposed, origin, version=None):
    courses, deadlines = facts(store, request)
    validate_plan(courses, request, proposed.tasks, deadlines, generated=origin == "ai")
    warnings = list(proposed.warnings)
    if not proposed.tasks:
        warnings.append("No tasks were generated for the supplied topics and availability.")
    if any(any(slot.day > deadline for slot in request.availability) for deadline in deadlines.values()):
        warnings.append("Some availability falls after a verified course deadline.")
    for course in courses:
        if not course["topics"]:
            warnings.append(f"Add verified topics for {course['code']}"[:240])
    data = PlanData(
        **request.model_dump(),
        tasks=proposed.tasks,
        warnings=warnings[:20],
        origin=origin,
        deadlines=deadlines,
        prompt_version=version,
    )
    row = store.one(
        """INSERT INTO nsu.study_plans(owner_id,state,data) VALUES (%s,'draft',%s) RETURNING *""",
        (store.owner, Jsonb(data.model_dump(mode="json"))),
    )
    return view(row)


def view(row):
    return PlanView(
        id=row["id"],
        state=row["state"],
        data=PlanData.model_validate(row["data"]),
        updated_at=row["updated_at"],
    )


def review(store, plan_id, review_request):
    store.profile(lock=True)
    row = store.one(
        "SELECT * FROM nsu.study_plans WHERE owner_id=%s AND id=%s FOR UPDATE",
        (store.owner, plan_id),
        required=True,
    )
    if row["state"] != "draft":
        raise Problem(409, "plan_already_reviewed")
    data = PlanData.model_validate(row["data"])
    created_tasks = []
    edited = review_request.tasks is not None
    if review_request.action == "edit" and not edited:
        raise Problem(422, "plan_edit_required")
    if review_request.action == "reject":
        if edited:
            raise Problem(422, "invalid_plan_review")
        state = "rejected"
    else:
        tasks = review_request.tasks if edited else data.tasks
        request = PlanRequest(**data.model_dump(include=set(PlanRequest.model_fields)))
        courses, deadlines = facts(store, request)
        validate_plan(courses, request, tasks, deadlines, generated=False)
        data = data.model_copy(update={"tasks": tasks, "deadlines": deadlines})
        state = "draft"
        if review_request.action == "accept":
            if not tasks:
                raise Problem(422, "empty_plan")
            active = store.one(
                "SELECT id FROM nsu.study_plans WHERE owner_id=%s AND state='active'", (store.owner,)
            )
            if active and not review_request.replace_active:
                raise Problem(409, "active_plan_exists")
            if active:
                store.run(
                    """UPDATE nsu.study_plans SET state='archived',updated_at=now()
                    WHERE owner_id=%s AND id=%s""",
                    (store.owner, active["id"]),
                )
                store.run(
                    """DELETE FROM nsu.notifications WHERE owner_id=%s AND task_id IN
                    (SELECT id FROM nsu.tasks WHERE owner_id=%s AND plan_id=%s)""",
                    (store.owner, store.owner, active["id"]),
                )
            state = "active"
            for task in tasks:
                fields = task.model_dump(exclude={"course_id"}, mode="json")
                saved = store.save(
                    Table.TASKS,
                    fields,
                    course_id=task.course_id,
                    occurred_on=task.due_date,
                    plan_id=plan_id,
                    source=data.origin,
                )
                created_tasks.append(saved)
    changed = store.one(
        """UPDATE nsu.study_plans SET state=%s,data=%s,updated_at=now()
      WHERE owner_id=%s AND id=%s RETURNING *""",
        (state, Jsonb(data.model_dump(mode="json")), store.owner, plan_id),
    )
    for saved in created_tasks:
        reconcile(store, saved, "tasks")
    store.audit(f"plan.{review_request.action}", plan_id)
    return view(changed)
