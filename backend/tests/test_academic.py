from datetime import date
from decimal import Decimal
from uuid import uuid4

from app.academic.calculations import attendance_metrics, gpa_scenario, grade_metrics, policy_issues
from app.academic.models import AssessmentRule, GPAScale, PolicyData, Simulation
from app.core.models import Assessment, Attendance, History, Result


def policy():
    return PolicyData.model_validate(
        {
            "categories": [{"name": "quiz", "weight": 95, "slots": 3, "best_n": 2}],
            "attendance": {"method": "equal_weight", "marks": 5, "planned_sessions": 24},
            "thresholds": {"A": 90, "B": 80, "F": 0},
        }
    )


def test_attendance_reference_case_and_unknown():
    entries = [
        Attendance(day=date(2026, 1, 1), status=status)
        for status in ("missed", "attended", "unknown", "upcoming")
    ]
    metrics = attendance_metrics(entries, policy())
    assert metrics.estimated_loss == Decimal(5) / Decimal(24)
    assert metrics.denominator == 2
    assert metrics.percentage == Decimal("50.00")
    assert metrics.unknown == 1 and metrics.upcoming == 1
    assert metrics.estimate_status == "incomplete"
    assert attendance_metrics([], None).percentage is None


def test_best_n_actual_zero_and_pending_simulation():
    assessment = Assessment(title="Quiz", category="Quiz", maximum=10)
    zero = Result(score=0, state="actual", classification="official")
    pending = Result(state="pending", classification="official")
    high = Result(score=8, state="actual", classification="official")
    ids = [uuid4(), uuid4(), uuid4()]
    rows = list(zip(ids, [assessment] * 3, [zero, high, pending], strict=True))
    attendance = attendance_metrics([], policy())
    baseline = grade_metrics(policy(), rows, attendance, Simulation(target="A"))
    assert baseline.status == "incomplete"
    assert baseline.earned == Decimal("38.00")
    assert baseline.maximum_attainable == Decimal("90.50")
    assert baseline.contributions[0].status == "actual"
    assert baseline.contributions[0].score == 0
    assert baseline.contributions[2].score is None
    simulated = grade_metrics(policy(), rows, attendance, Simulation(scores={ids[2]: 7}, target="A"))
    assert simulated.earned == Decimal("71.25")
    assert not simulated.target_feasible
    assert simulated.contributions[2].status == "hypothetical"


def test_unsupported_policy_returns_unavailable():
    data = policy().model_copy(update={"unsupported_rules": ["Curved grade"]})
    assert policy_issues(data) == ["unsupported_rules"]
    metrics = grade_metrics(data, [], attendance_metrics([], data), Simulation())
    assert metrics.status == "unavailable" and metrics.earned is None
    assert "thresholds_must_cover_zero" in policy_issues(
        PolicyData(categories=[AssessmentRule(name="Final", weight=100, slots=1)], thresholds={"A": 90})
    )


def test_confirmed_gpa_retake_rules():
    base = History(
        course_key="ALG",
        title="Algorithms",
        term="Fall",
        completed_on=date(2025, 12, 1),
        credits=3,
        grade="D",
    )
    proposed = base.model_copy(update={"completed_on": date(2026, 4, 1), "term": "Spring", "grade": "A"})
    scale = GPAScale(
        confirmed_credit_rules=True,
        confirmed_grade_points=True,
        confirmed_retake_rules=True,
        grade_points={"D": 1, "A": 4},
        retakes="latest_attempt",
        history_complete=True,
    )
    latest = gpa_scenario([base], [proposed], scale, "Spring")
    assert latest.gpa == latest.cgpa == Decimal("4.00")
    all_attempts = gpa_scenario(
        [base], [proposed], scale.model_copy(update={"retakes": "all_attempts"}), "Spring"
    )
    assert all_attempts.cgpa == Decimal("2.50")
    assert (
        gpa_scenario([], [proposed], scale.model_copy(update={"history_complete": False}), "Spring").status
        == "unavailable"
    )
