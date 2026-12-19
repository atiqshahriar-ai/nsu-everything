from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.core.models import LongText, Mark, Model, Percent, Provenance, Text


class Evidence(Model):
    quote: Annotated[str, Field(min_length=1, max_length=400)]
    page: int | None = Field(default=None, ge=1, le=30)


class AssessmentRule(Model):
    name: Text
    weight: Percent
    slots: int = Field(ge=1, le=100)
    best_n: int | None = Field(default=None, ge=1, le=100)

    @model_validator(mode="after")
    def validate_n(self):
        if self.best_n is not None and self.best_n > self.slots:
            raise ValueError("best_n exceeds scheduled assessments")
        return self


class AttendanceRule(Model):
    method: Literal["equal_weight", "unsupported"]
    marks: Percent
    planned_sessions: int | None = Field(default=None, ge=1, le=500)


class PolicyData(Model):
    categories: list[AssessmentRule] = Field(default_factory=list, max_length=30)
    attendance: AttendanceRule | None = None
    thresholds: dict[Text, Percent] = Field(default_factory=dict, max_length=30)
    unsupported_rules: list[Text] = Field(default_factory=list, max_length=20)
    uncertainty: list[Text] = Field(default_factory=list, max_length=20)
    evidence: list[Evidence] = Field(default_factory=list, max_length=30)


class PolicyDraft(Model):
    course_id: UUID
    policy: PolicyData


class OutlineInput(Model):
    course_id: UUID
    text: LongText


class PolicyReview(Model):
    action: Literal["edit", "confirm", "reject"]
    policy: PolicyData | None = None


class PolicyView(Model):
    id: UUID
    course_id: UUID
    version: int
    state: Literal["draft", "confirmed", "rejected"]
    current: bool
    outline_digest: str | None
    policy: PolicyData
    issues: list[str]


class AttendanceMetrics(Model):
    attended: int
    missed: int
    unknown: int
    upcoming: int
    denominator: int
    percentage: Decimal | None
    estimated_loss: Decimal | None
    estimate_status: Literal["estimated", "incomplete", "unavailable"]
    planned_sessions: int | None = None


class Simulation(Model):
    scores: dict[UUID, Mark] = Field(default_factory=dict, max_length=100)
    target: Text | None = None


class Contribution(Model):
    assessment_id: UUID
    status: Literal["actual", "pending", "unknown", "hypothetical"]
    score: Decimal | None
    weighted: Decimal | None
    included_in_best: bool = False
    provenance: Provenance | None = None


class GradeMetrics(Model):
    classification: Literal["estimated"] = "estimated"
    status: Literal["calculated", "incomplete", "unavailable"]
    reason: str | None = None
    policy_id: UUID | None = None
    earned: Decimal | None = None
    remaining_attainable: Decimal | None = None
    maximum_attainable: Decimal | None = None
    estimated_grade: str | None = None
    target_feasible: bool | None = None
    official_grade: str | None = None
    official_provenance: Provenance | None = None
    contributions: list[Contribution] = Field(default_factory=list)


class GPAScale(Model):
    confirmed_credit_rules: Literal[True]
    confirmed_grade_points: Literal[True]
    confirmed_retake_rules: Literal[True]
    grade_points: dict[Text, Annotated[Decimal, Field(ge=0, le=10, decimal_places=4)]] = Field(
        min_length=1, max_length=30
    )
    retakes: Literal["all_attempts", "latest_attempt"]
    history_complete: bool = False


class GPAView(Model):
    classification: Literal["simulated"] = "simulated"
    status: Literal["calculated", "unavailable"]
    gpa: Decimal | None = None
    cgpa: Decimal | None = None
    attempted_credits: Decimal | None = None
    reason: str | None = None
