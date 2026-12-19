from datetime import datetime, time, timedelta

from psycopg.types.json import Jsonb

from app.core.config import DHAKA
from app.core.models import Event, Notification, Preferences, Task


def reconcile(store, row, target_type, settings=None):
    settings = settings or Preferences.model_validate(store.profile()["settings"])
    config = settings.notifications
    key = f"{target_type}:{row['id']}"
    if (
        target_type == "tasks"
        and row.get("plan_id")
        and not store.one(
            "SELECT 1 FROM nsu.study_plans WHERE owner_id=%s AND id=%s AND state='active'",
            (store.owner, row["plan_id"]),
        )
    ):
        remove_reminder(store, row["id"], target_type)
        return
    parsed = (
        Event.model_validate(row["data"]) if target_type == "calendar" else Task.model_validate(row["data"])
    )
    kind = parsed.kind if isinstance(parsed, Event) else "task"
    if (
        not config.enabled
        or kind not in config.categories
        or (isinstance(parsed, Task) and parsed.state == "completed")
    ):
        remove_reminder(store, row["id"], target_type)
        return

    if isinstance(parsed, Event):
        timestamp = parsed.starts_at or datetime.combine(parsed.day, time(9), DHAKA)
        classification = parsed.classification
    else:
        timestamp = datetime.combine(parsed.due_date, time(9), DHAKA)
        classification = "confirmed"

    delivery = timestamp - timedelta(minutes=config.lead_minutes)
    notice = Notification(
        title=parsed.title,
        kind=kind,
        target_type=target_type,
        target_id=row["id"],
        deliver_at=delivery,
        classification=classification,
    )
    data = notice.model_dump(mode="json")
    store.run(
        """INSERT INTO nsu.notifications
      (owner_id,course_id,connection_id,source,occurred_on,reminder_key,deliver_at,data,event_id,task_id)
      VALUES (%s,%s,%s,'system',%s,%s,%s,%s,%s,%s)
      ON CONFLICT(owner_id,reminder_key) DO UPDATE SET deliver_at=excluded.deliver_at,
        course_id=excluded.course_id,connection_id=excluded.connection_id,
        occurred_on=excluded.occurred_on,updated_at=now(),
        data=CASE WHEN nsu.notifications.data-'read'=excluded.data-'read'
          THEN nsu.notifications.data ELSE excluded.data END
      WHERE nsu.notifications.data-'read' IS DISTINCT FROM excluded.data-'read'
        OR nsu.notifications.course_id IS DISTINCT FROM excluded.course_id""",
        (
            store.owner,
            row["course_id"],
            row["connection_id"],
            delivery.astimezone(DHAKA).date(),
            key,
            delivery,
            Jsonb(data),
            row["id"] if target_type == "calendar" else None,
            row["id"] if target_type == "tasks" else None,
        ),
    )


def remove_reminder(store, record_id, target_type):
    store.run(
        "DELETE FROM nsu.notifications WHERE owner_id=%s AND reminder_key=%s",
        (store.owner, f"{target_type}:{record_id}"),
    )


def rebuild(store, preferences):
    from app.core.errors import Problem
    from app.database.store import Table

    for table, kind in ((Table.EVENTS, "calendar"), (Table.TASKS, "tasks")):
        rows = store.records(table, limit=10001)
        if len(rows) > 10000:
            raise Problem(409, "notification_rebuild_limit")
        for row in rows:
            reconcile(store, row, kind, preferences)
