from decimal import ROUND_HALF_UP, Decimal, localcontext
from uuid import UUID

from app.academic.models import (
    AttendanceMetrics,
    Contribution,
    GPAScale,
    GPAView,
    GradeMetrics,
    PolicyData,
    Simulation,
)
from app.core.errors import Problem
from app.core.models import Assessment, Attendance, History, Result

ZERO = Decimal(0)
HUNDRED = Decimal(100)


def rounded(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def policy_issues(policy: PolicyData):
    issues = []
    if not policy.categories:
        issues.append("missing_categories")
    if len({rule.name.casefold() for rule in policy.categories}) != len(policy.categories):
        issues.append("duplicate_category")
    if (
        sum(rule.weight for rule in policy.categories)
        + (policy.attendance.marks if policy.attendance else ZERO)
        != HUNDRED
    ):
        issues.append("weights_must_total_100")
    if any(rule.weight <= 0 for rule in policy.categories):
        issues.append("invalid_weight")
    if not policy.thresholds or min(policy.thresholds.values()) != ZERO:
        issues.append("thresholds_must_cover_zero")
    if len(set(policy.thresholds.values())) != len(policy.thresholds):
        issues.append("conflicting_thresholds")
    if policy.attendance and (
        policy.attendance.method != "equal_weight" or policy.attendance.planned_sessions is None
    ):
        issues.append("unsupported_attendance")
    if policy.unsupported_rules:
        issues.append("unsupported_rules")
    if policy.uncertainty:
        issues.append("unresolved_uncertainty")
    return issues


def attendance_metrics(entries: list[Attendance], policy: PolicyData | None):
    counts = dict.fromkeys(("attended", "missed", "unknown", "upcoming"), 0)
    for entry in entries:
        if entry.eligible:
            counts[entry.status] += 1
    return attendance_from_counts(counts, policy)


def attendance_from_counts(counts, policy):
    known = counts["attended"] + counts["missed"]
    rule = policy.attendance if policy else None
    planned = rule.planned_sessions if rule else None
    valid = (
        rule
        and rule.method == "equal_weight"
        and planned
        and (known + counts["unknown"] + counts["upcoming"] <= planned)
    )
    loss = Decimal(counts["missed"]) * rule.marks / planned if valid and known else None
    status = "unavailable"
    if valid:
        status = "estimated" if known == planned else "incomplete"
    return AttendanceMetrics(
        **counts,
        denominator=known,
        percentage=rounded(Decimal(counts["attended"]) * 100 / known) if known else None,
        estimated_loss=loss,
        estimate_status=status,
        planned_sessions=planned,
    )


def grade_metrics(
    policy: PolicyData | None,
    rows: list[tuple[UUID, Assessment, Result | None]],
    attendance: AttendanceMetrics,
    simulation: Simulation,
    policy_id=None,
    official=None,
):
    base = {"policy_id": policy_id, "official_grade": official}
    if set(simulation.scores) - {row[0] for row in rows}:
        raise Problem(422, "invalid_simulation_assessment")
    for key, assessment, result in rows:
        if key in simulation.scores and (
            assessment.maximum is None
            or simulation.scores[key] > assessment.maximum
            or (result is not None and result.state == "actual")
        ):
            raise Problem(422, "invalid_simulation_score")
    if policy is None or policy_issues(policy):
        return GradeMetrics(status="unavailable", reason="valid_confirmed_policy_required", **base)
    if simulation.target is not None and simulation.target not in policy.thresholds:
        raise Problem(422, "unknown_target_grade")
    categories = {rule.name.casefold(): [] for rule in policy.categories}
    for key, assessment, result in rows:
        category = (assessment.category or "").casefold()
        if category not in categories or assessment.maximum is None:
            return GradeMetrics(status="unavailable", reason="assessment_mapping_incomplete", **base)
        score = simulation.scores.get(key, result.score if result else None)
        state = "hypothetical" if key in simulation.scores else result.state if result else "unknown"
        if score is not None and score > assessment.maximum:
            return GradeMetrics(status="unavailable", reason="source_score_out_of_range", **base)
        categories[category].append((key, state, score, assessment.maximum))

    earned = ceiling = ZERO
    details = []
    incomplete = False
    with localcontext() as ctx:
        ctx.prec = 36
        for rule in policy.categories:
            scores = categories[rule.name.casefold()]
            if len(scores) > rule.slots:
                return GradeMetrics(status="unavailable", reason="too_many_assessments", **base)
            n = rule.best_n or rule.slots
            factor = rule.weight / n
            known = sorted(
                ((score / maximum, key) for key, _, score, maximum in scores if score is not None),
                reverse=True,
            )
            remaining = rule.slots - len(known)
            incomplete |= remaining > 0
            selected = {key for _, key in known[:n]}
            earned += sum((ratio * factor for ratio, _ in known[:n]), ZERO)
            upper = sorted([ratio for ratio, _ in known] + [Decimal(1)] * remaining, reverse=True)
            ceiling += sum(upper[:n], ZERO) * factor
            for key, state, score, maximum in scores:
                details.append(
                    Contribution(
                        assessment_id=key,
                        status=state,
                        score=score,
                        weighted=rounded(score / maximum * factor)
                        if score is not None and key in selected
                        else None,
                        included_in_best=key in selected,
                    )
                )
        if policy.attendance:
            rule = policy.attendance
            if attendance.estimate_status == "unavailable":
                return GradeMetrics(status="unavailable", reason="attendance_policy_mismatch", **base)
            factor = rule.marks / rule.planned_sessions
            earned += factor * attendance.attended
            ceiling += rule.marks - factor * attendance.missed
            incomplete |= attendance.denominator != rule.planned_sessions
        estimated = next(
            grade
            for grade, threshold in sorted(policy.thresholds.items(), key=lambda item: item[1], reverse=True)
            if rounded(earned) >= threshold
        )
        target = simulation.target
        maximum = rounded(ceiling)
        return GradeMetrics(
            status="incomplete" if incomplete else "calculated",
            earned=rounded(earned),
            remaining_attainable=rounded(max(ZERO, ceiling - earned)),
            maximum_attainable=maximum,
            estimated_grade=estimated if not incomplete else None,
            target_feasible=maximum >= policy.thresholds[target] if target else None,
            contributions=details,
            **base,
        )


def gpa_scenario(actual: list[History], proposed: list[History], scale: GPAScale, target_term: str):
    if not scale.history_complete:
        return GPAView(status="unavailable", reason="history_completeness_unconfirmed")
    all_attempts = actual + proposed
    if not all_attempts or any(attempt.grade not in scale.grade_points for attempt in all_attempts):
        return GPAView(status="unavailable", reason="missing_grade_points_or_history")

    def evaluate(attempts):
        if scale.retakes == "latest_attempt":
            selected = {}
            for attempt in sorted(attempts, key=lambda item: item.completed_on):
                key = attempt.course_key.casefold()
                if key in selected and selected[key].completed_on == attempt.completed_on:
                    raise Problem(422, "ambiguous_retake_order")
                selected[key] = attempt
            attempts = list(selected.values())
        credits = sum((attempt.credits for attempt in attempts), ZERO)
        points = sum((attempt.credits * scale.grade_points[attempt.grade] for attempt in attempts), ZERO)
        return (rounded(points / credits) if credits else None), credits

    gpa, _ = evaluate([attempt for attempt in all_attempts if attempt.term == target_term])
    cgpa, credits = evaluate(all_attempts)
    return GPAView(status="calculated", gpa=gpa, cgpa=cgpa, attempted_credits=credits)
