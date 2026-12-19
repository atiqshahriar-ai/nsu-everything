from datetime import date
from uuid import UUID

from app.core.config import DHAKA
from app.core.models import Event, Model, Record, record
from app.database.store import Table


class CalendarItem(Record[Event]):
    conflict_ids: list[UUID]
    possible_duplicate_ids: list[UUID]


def event_links(store, event, course_id, *, ignore=None):
    # Earlier events may span several days. Fetch their indexed date when possible.
    last_day = event.ends_at.astimezone(DHAKA).date() if event.ends_at else event.day
    rows = store.records(
        Table.EVENTS,
        filters=[
            "t.occurred_on<=%s",
            "coalesce(((t.data->>'ends_at')::timestamptz AT TIME ZONE 'Asia/Dhaka')::date,t.occurred_on)>=%s",
        ],
        params=[max(last_day, event.day), event.day],
        limit=2001,
    )
    conflicts, duplicates = [], []
    for row in rows:
        if row["id"] == ignore:
            continue
        other = Event.model_validate(row["data"])
        if (
            other.day == event.day
            and other.kind == event.kind
            and other.title.casefold() == event.title.casefold()
            and other.starts_at == event.starts_at
            and row["course_id"] == course_id
        ):
            duplicates.append(row["id"])
        if event.starts_at is None or other.starts_at is None:
            continue
        start, other_start = event.starts_at, other.starts_at
        end, other_end = event.ends_at, other.ends_at
        if (
            start == other_start
            or (other_end and other_start <= start < other_end)
            or (end and start <= other_start < end)
        ):
            conflicts.append(row["id"])
    return conflicts, duplicates


def calendar_item(store, row):
    item = record(row, Event)
    conflicts, duplicates = event_links(store, item.data, item.course_id, ignore=item.id)
    return CalendarItem(**item.model_dump(), conflict_ids=conflicts, possible_duplicate_ids=duplicates)


class DateRange(Model):
    start: date
    end: date
