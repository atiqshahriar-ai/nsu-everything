from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Generic, Literal, TypeVar
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.core.config import DHAKA

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
LongText = Annotated[str, StringConstraints(min_length=1, max_length=12000)]
Minutes = Annotated[int, Field(ge=5, le=480)]
Mark = Annotated[Decimal, Field(ge=0, le=100000, max_digits=12, decimal_places=6)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=9, decimal_places=6)]
ProviderName = Literal["gmail", "classroom", "canvas", "rds3"]
Origin = Literal["manual", "import", "mock", "developer", "live", "ai", "system"]
TaskState = Literal["pending", "in_progress", "completed"]
T = TypeVar("T")


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ErrorResponse(Model):
    code: str
    message: str


class Health(Model):
    status: str


class Page(Model, Generic[T]):
    items: list[T]
    limit: int
    offset: int
    next_offset: int | None


class Provenance(Model):
    source: Origin
    provider: ProviderName | None = None
    source_id: str | None = None
    source_url: str | None = None
    last_sync_at: datetime | None = None
    stale: bool = False


class Record(Model, Generic[T]):
    id: UUID
    course_id: UUID | None
    date: date | None
    created_at: datetime
    updated_at: datetime
    provenance: Provenance
    data: T


def record(row, schema):
    return Record[schema](
        id=row["id"],
        course_id=row["course_id"],
        date=row["occurred_on"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        provenance=Provenance(
            source=row["source"],
            provider=row.get("provider"),
            source_id=row["source_id"],
            source_url=row["source_url"],
            last_sync_at=row.get("last_success"),
            stale=row.get("stale", False),
        ),
        data=schema.model_validate(row["data"]),
    )


class NotificationSettings(Model):
    enabled: bool = True
    categories: set[Literal["deadline", "exam", "class", "university", "personal", "task"]] = {
        "deadline",
        "exam",
        "task",
    }
    lead_minutes: int = Field(default=1440, ge=0, le=10080)


class Preferences(Model):
    timezone: Literal["Asia/Dhaka", "UTC"] = "Asia/Dhaka"
    ai_consent: bool = False
    notifications: NotificationSettings = Field(default_factory=NotificationSettings)


class ProfileInput(Model):
    display_name: Text


class Profile(Model):
    id: UUID
    display_name: str
    settings: Preferences


class TermInput(Model):
    label: Text
    starts_on: date | None = None
    ends_on: date | None = None

    @model_validator(mode="after")
    def dates_are_ordered(self):
        if self.starts_on and self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("End date precedes start date")
        return self


class Term(TermInput):
    id: UUID


class CourseInput(Model):
    term_id: UUID
    code: Text
    title: Text
    section: Text | None = None
    topics: list[Text] = Field(default_factory=list, max_length=100)


class Course(CourseInput):
    id: UUID


class Mapping(Model):
    id: UUID
    connection_id: UUID
    course_id: UUID
    source_id: str
    source_term: str | None
    source_section: str | None
    mapping_confirmed: bool


class Message(Model):
    title: Text
    body: str = Field(max_length=12000)
    kind: Literal["email", "announcement"]
    category: Literal["general", "deadline", "exam", "schedule", "material"] = "general"
    received_at: AwareDatetime | None = None


class Material(Model):
    title: Text
    kind: Literal["file", "module", "link", "outline", "other"]
    access: Literal["available", "restricted", "unknown"] = "unknown"


class Assessment(Model):
    title: Text
    category: Text | None = None
    maximum: Mark | None = None
    due_date: date | None = None
    due_at: AwareDatetime | None = None
    submission: Literal["pending", "submitted", "returned", "unknown"] = "unknown"

    @model_validator(mode="after")
    def validate_due(self):
        if self.due_at and self.due_date != self.due_at.astimezone(DHAKA).date():
            raise ValueError("Due date must match Asia/Dhaka timestamp")
        if self.maximum is not None and self.maximum <= 0:
            raise ValueError("Maximum must be positive")
        return self


class Result(Model):
    score: Mark | None = None
    state: Literal["actual", "pending", "unknown"]
    classification: Literal["official", "student_reported"]

    @model_validator(mode="after")
    def validate_score(self):
        if (self.state == "actual") != (self.score is not None):
            raise ValueError("An actual result must carry a score")
        return self


class PublishedGrade(Model):
    grade: Text
    term: str | None = None
    credits: Mark | None = None
    classification: Literal["official"] = "official"


class Event(Model):
    title: Text
    kind: Literal["deadline", "exam", "class", "university", "personal"]
    day: date
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    timezone: Literal["Asia/Dhaka"] = "Asia/Dhaka"
    classification: Literal["confirmed", "official"] = "confirmed"

    @model_validator(mode="after")
    def validate_time(self):
        if self.starts_at and self.starts_at.astimezone(DHAKA).date() != self.day:
            raise ValueError("Event date must match Asia/Dhaka timestamp")
        if self.ends_at and (self.starts_at is None or self.ends_at <= self.starts_at):
            raise ValueError("End must follow start")
        return self


class EventInput(Model):
    course_id: UUID | None = None
    event: Event


class Attendance(Model):
    day: date
    status: Literal["attended", "missed", "unknown", "upcoming"]
    eligible: bool = True
    starts_at: AwareDatetime | None = None
    classification: Literal["student_reported", "authorized_import"] = "student_reported"

    @model_validator(mode="after")
    def attendance_date(self):
        if self.starts_at and self.starts_at.astimezone(DHAKA).date() != self.day:
            raise ValueError("Session date must match Asia/Dhaka timestamp")
        return self


class Summary(Model):
    attended: int = Field(ge=0)
    held: int = Field(ge=0)

    @model_validator(mode="after")
    def valid_counts(self):
        if self.attended > self.held:
            raise ValueError("Attended exceeds held")
        return self


class History(Model):
    course_key: Text
    title: Text
    term: Text
    completed_on: date
    credits: Annotated[Decimal, Field(gt=0, le=30, max_digits=5, decimal_places=2)]
    grade: Text
    classification: Literal["official", "student_reported", "authorized_import"] = "student_reported"


class HistoryOverview(Model):
    term: Text | None = None
    as_of: date
    credits: Mark
    gpa: Annotated[Decimal, Field(ge=0, le=10)] | None = None
    cgpa: Annotated[Decimal, Field(ge=0, le=10)] | None = None
    classification: Literal["official", "authorized_import", "student_reported"]


class Task(Model):
    title: Text
    topic: Text | None = None
    due_date: date
    duration_minutes: Minutes
    state: TaskState = "pending"


class TaskInput(Model):
    course_id: UUID | None = None
    plan_id: UUID | None = None
    task: Task


class TaskView(Record[Task]):
    plan_id: UUID | None
    overdue: bool


class Notification(Model):
    title: Text
    kind: Literal["deadline", "exam", "class", "university", "personal", "task"]
    target_type: Literal["calendar", "tasks"]
    target_id: UUID
    deliver_at: datetime
    read: bool = False
    classification: Literal["confirmed", "official"] = "confirmed"


class ReadInput(Model):
    read: bool


class Review(Model):
    action: Literal["confirm", "reject"]
