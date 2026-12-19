"""Additional clearly fictional records for the portable workspace demo."""

from datetime import timedelta

from app.core.models import Assessment, Attendance, Event, History, Material, Message, Result, Task
from app.database.store import Table
from app.notifications.service import reconcile


def enrich(store, today, name, first_course_id, term_id):
    first_name = {"demo-alice": "Alice", "demo-bob": "Bob"}[name]
    store.run(
        "UPDATE nsu.profiles SET display_name=%s WHERE owner_id=%s",
        (first_name + " · demo student", store.owner),
    )
    history_term = store.one(
        """INSERT INTO nsu.terms(owner_id,label,starts_on,ends_on) VALUES (%s,%s,%s,%s) RETURNING id""",
        (store.owner, "Fictional previous term", today - timedelta(days=150), today - timedelta(days=40)),
    )
    course_ids = [first_course_id]
    for code, title, topics, section in (
        ("DEMO215", "Visual Communication", '["Composition","Contrast","Typography"]', "02"),
        ("DEMO308", "Data Systems", '["Indexes","Transactions","Query plans"]', "01"),
    ):
        course = store.one(
            """INSERT INTO nsu.courses(owner_id,term_id,code,title,section,topics)
            VALUES (%s,%s,%s,%s,%s,%s::jsonb) RETURNING id""",
            (store.owner, term_id, code, title, section, topics),
        )
        course_ids.append(course["id"])
    store.run(
        """INSERT INTO nsu.courses(owner_id,term_id,code,title,section) VALUES (%s,%s,'DEMO120','Computing Foundations','01')""",
        (store.owner, history_term["id"]),
    )
    for course_id, day_offset, title, kind in (
        (course_ids[1], 2, "Editorial layout exercise", "deadline"),
        (course_ids[2], 3, "Data Systems practice exam", "exam"),
        (course_ids[0], 4, "Graph traversal lab", "deadline"),
    ):
        event = Event(title=title, kind=kind, day=today + timedelta(days=day_offset))
        saved = store.save(
            Table.EVENTS,
            event.model_dump(mode="json"),
            course_id=course_id,
            occurred_on=event.day,
            source="mock",
        )
        reconcile(store, saved, "calendar")
    for course_id, title, text in (
        (
            course_ids[1],
            "Studio critique resources",
            "Review alignment, hierarchy and contrast before the studio critique.",
        ),
        (
            course_ids[2],
            "Database lab office hours",
            "Review the fictional indexing examples before the next lab.",
        ),
    ):
        message = Message(title=title, body=text, kind="announcement")
        store.save(
            Table.MESSAGES,
            message.model_dump(mode="json"),
            course_id=course_id,
            occurred_on=today - timedelta(days=1),
            source="mock",
        )
    for offset, status in ((2, "attended"), (4, "attended"), (6, "unknown")):
        attendance = Attendance(day=today - timedelta(days=offset), status=status)
        store.save(
            Table.ATTENDANCE,
            attendance.model_dump(mode="json"),
            course_id=first_course_id,
            occurred_on=attendance.day,
            source="mock",
        )
    due = today + timedelta(days=4)
    exercise = Assessment(title="Graph traversal lab", category="quiz", maximum=10, due_date=due)
    assessment = store.save(
        Table.ASSESSMENTS,
        exercise.model_dump(mode="json"),
        course_id=first_course_id,
        occurred_on=due,
        source="mock",
    )
    result = Result(state="pending", classification="student_reported")
    store.save(
        Table.RESULTS,
        result.model_dump(mode="json"),
        course_id=first_course_id,
        assessment_id=assessment["id"],
        source="mock",
    )
    material = Material(title="Graphs and trees study guide", kind="file", access="restricted")
    store.save(Table.MATERIALS, material.model_dump(mode="json"), source="mock", course_id=first_course_id)
    for course_id, title, topic, minutes in (
        (first_course_id, "Review graph traversal", "Graphs", 35),
        (course_ids[2], "Sketch an index strategy", "Indexes", 25),
    ):
        task = Task(title=title, topic=topic, duration_minutes=minutes, due_date=today)
        saved = store.save(
            Table.TASKS, task.model_dump(mode="json"), occurred_on=today, course_id=course_id, source="mock"
        )
        reconcile(store, saved, "tasks")
    past = History(
        course_key="DEMO120",
        title="Computing Foundations",
        term="Fictional previous term",
        completed_on=today - timedelta(days=45),
        credits=3,
        grade="B",
    )
    store.save(Table.HISTORY, past.model_dump(mode="json"), occurred_on=past.completed_on, source="mock")
