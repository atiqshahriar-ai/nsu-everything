from datetime import datetime

from psycopg.types.json import Jsonb

from app.academic.calculations import attendance_metrics, grade_metrics, policy_issues
from app.academic.models import PolicyData, PolicyView, Simulation
from app.core.config import DHAKA
from app.core.errors import Problem
from app.core.models import Assessment, Attendance, PublishedGrade, Result, Summary, record
from app.database.store import Table

classifications = {"live": "official", "manual": "student_reported", "import": "authorized_import"}


def policy_view(row):
    data = PolicyData.model_validate(row["data"])
    return PolicyView(
        id=row["id"],
        course_id=row["course_id"],
        version=row["version"],
        state=row["state"],
        current=row["current"],
        outline_digest=row["outline_digest"],
        policy=data,
        issues=policy_issues(data),
    )


def policy_for(store, course_id):
    row = store.one(
        """SELECT * FROM nsu.policies WHERE owner_id=%s AND course_id=%s AND current""",
        (store.owner, course_id),
    )
    return policy_view(row) if row else None


def draft(store, course_id, policy, digest=None, requested_at=None):
    store.course(course_id, lock=True)
    if digest:
        if store.one(
            """SELECT 1 FROM nsu.policies WHERE owner_id=%s AND course_id=%s
                AND outline_requested_at>%s LIMIT 1""",
            (store.owner, course_id, requested_at),
        ):
            raise Problem(409, "outline_superseded")
        store.run(
            """UPDATE nsu.policies SET current=false,updated_at=now() WHERE owner_id=%s
          AND course_id=%s AND current AND outline_digest IS DISTINCT FROM %s""",
            (store.owner, course_id, digest),
        )
    row = store.one(
        """INSERT INTO nsu.policies(owner_id,course_id,version,state,outline_digest,outline_requested_at,data)
      SELECT %s,%s,coalesce(max(version),0)+1,'draft',%s,%s,%s FROM nsu.policies
      WHERE owner_id=%s AND course_id=%s RETURNING *""",
        (
            store.owner,
            course_id,
            digest,
            requested_at,
            Jsonb(policy.model_dump(mode="json")),
            store.owner,
            course_id,
        ),
    )
    return policy_view(row)


def review_policy(store, policy_id, payload):
    base = store.one(
        "SELECT course_id FROM nsu.policies WHERE owner_id=%s AND id=%s",
        (store.owner, policy_id),
        required=True,
    )
    store.course(base["course_id"], lock=True)
    row = store.one(
        "SELECT * FROM nsu.policies WHERE owner_id=%s AND id=%s FOR UPDATE",
        (store.owner, policy_id),
        required=True,
    )
    if row["state"] != "draft":
        raise Problem(409, "policy_already_reviewed")
    policy = payload.policy or PolicyData.model_validate(row["data"])
    if payload.action == "edit" and payload.policy is None:
        raise Problem(422, "policy_edit_required")
    if payload.action == "reject" and payload.policy is not None:
        raise Problem(422, "invalid_policy_review")
    state = {"edit": "draft", "reject": "rejected", "confirm": "confirmed"}[payload.action]
    if state == "confirmed":
        if policy_issues(policy):
            raise Problem(422, "policy_invalid")
        if row["outline_digest"] and store.one(
            """SELECT 1 FROM nsu.policies WHERE owner_id=%s
            AND course_id=%s AND version>%s AND outline_digest IS NOT NULL AND outline_digest<>%s LIMIT 1""",
            (store.owner, row["course_id"], row["version"], row["outline_digest"]),
        ):
            raise Problem(409, "outline_superseded")
        store.run(
            "UPDATE nsu.policies SET current=false,updated_at=now() WHERE owner_id=%s AND course_id=%s",
            (store.owner, row["course_id"]),
        )
    changed = store.one(
        """UPDATE nsu.policies SET state=%s,current=%s,data=%s,updated_at=now()
      WHERE owner_id=%s AND id=%s RETURNING *""",
        (state, state == "confirmed", Jsonb(policy.model_dump(mode="json")), store.owner, policy_id),
    )
    store.audit(f"policy.{payload.action}", policy_id)
    return policy_view(changed)


def attendance_view(store, course_id, policy=None):
    rows = store.records(Table.ATTENDANCE, filters=["t.course_id=%s"], params=[course_id], limit=2001)
    if len(rows) > 2000:
        raise Problem(409, "academic_record_limit")
    sessions = [record({**row, "data": row["correction"] or row["data"]}, Attendance) for row in rows]
    today = datetime.now(DHAKA).date()
    metrics = attendance_metrics(
        [
            session.data.model_copy(update={"status": "unknown"})
            if session.data.status == "upcoming" and session.data.day < today
            else session.data
            for session in sessions
        ],
        policy,
    )
    summaries = [
        record(row, Summary)
        for row in store.records(
            Table.SUMMARIES,
            filters=["t.course_id=%s"],
            params=[course_id],
            limit=100,
        )
    ]
    return sessions, summaries, metrics


def grade_view(store, course_id, simulation=None):
    store.course(course_id)
    policy = policy_for(store, course_id)
    assessments = store.records(Table.ASSESSMENTS, filters=["t.course_id=%s"], params=[course_id], limit=3001)
    if len(assessments) > 3000:
        raise Problem(409, "academic_record_limit")
    scores = store.records(
        Table.RESULTS,
        filters=["t.course_id=%s", "t.assessment_id IS NOT NULL"],
        params=[course_id],
        limit=3001,
    )
    official_rows = store.records(
        Table.COURSE_GRADES,
        filters=["t.course_id=%s", "t.source='live'"],
        params=[course_id],
        limit=1,
        recent=True,
    )
    published = record(official_rows[0], PublishedGrade) if official_rows else None
    result_map = {row["assessment_id"]: record(row, Result) for row in scores}
    assessment_sources = {row["id"]: record(row, Assessment).provenance for row in assessments}
    policy_data = policy.policy if policy else None
    _, _, attendance = attendance_view(store, course_id, policy_data)
    grades = grade_metrics(
        policy_data,
        [
            (
                row["id"],
                Assessment.model_validate(
                    {**row["data"], "category": row["category_override"] or row["data"].get("category")}
                ),
                result_map[row["id"]].data if row["id"] in result_map else None,
            )
            for row in assessments
        ],
        attendance,
        simulation or Simulation(),
        policy.id if policy else None,
        official=published.data.grade if published else None,
    )
    for contribution in grades.contributions:
        source = result_map.get(contribution.assessment_id)
        contribution.provenance = (
            source.provenance
            if source is not None and contribution.status == "actual"
            else assessment_sources[contribution.assessment_id]
        )
    if published:
        grades.official_provenance = published.provenance
    return grades
