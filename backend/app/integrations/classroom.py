from datetime import UTC, date, datetime, time
from decimal import Decimal
from urllib.parse import quote

from app.core.models import Assessment, Material, Message, Result
from app.database.store import Table
from app.integrations.base import Batch, Client, Item, SourceCourse, day_of, dt, label, safe_link

ORIGIN = "https://classroom.googleapis.com"


class Classroom:
    def __init__(self, http):
        self.http = http

    def fetch(self, credential):
        api = Client(ORIGIN, self.http, credential["access_token"])
        result = Batch()
        for course in api.google_pages("/v1/courses", "courses", {"courseStates": ["ACTIVE", "ARCHIVED"]}):
            key = str(course["id"])
            prefix = "/v1/courses/" + quote(key, safe="")
            result.courses.append(
                SourceCourse(
                    key,
                    label(course.get("name"), "Course"),
                    label(course.get("name"), "Course"),
                    section=label(course["section"], "Unknown section") if course.get("section") else None,
                )
            )
            for announcement in api.google_pages(prefix + "/announcements", "announcements"):
                stamp = dt(announcement.get("creationTime"))
                result.items.append(
                    Item(
                        Table.MESSAGES,
                        f"{key}:announcement:{announcement['id']}",
                        Message(
                            title="Classroom announcement",
                            body=announcement.get("text", "")[:12000],
                            kind="announcement",
                            received_at=stamp,
                        ),
                        key,
                        safe_link(announcement.get("alternateLink")),
                        day_of(stamp),
                    )
                )
            for coursework in api.google_pages(prefix + "/courseWork", "courseWork"):
                self._coursework(api, result, prefix, key, coursework)
            for entry in api.google_pages(prefix + "/courseWorkMaterials", "courseWorkMaterial"):
                source = f"{key}:material:{entry['id']}"
                result.items.append(
                    Item(
                        Table.MATERIALS,
                        source,
                        Material(
                            title=label(entry.get("title"), "Course material"), kind="other", access="unknown"
                        ),
                        key,
                        safe_link(entry.get("alternateLink")),
                    )
                )
                self._materials(result, key, source, entry.get("materials", []))
        return result

    def _coursework(self, api, batch, prefix, course, row):
        key = f"{course}:work:{row['id']}"
        raw_date, raw_time = row.get("dueDate"), row.get("dueTime")
        day = date(raw_date["year"], raw_date["month"], raw_date["day"]) if raw_date else None
        stamp = (
            datetime.combine(
                day,
                time(
                    raw_time.get("hours", 0),
                    raw_time.get("minutes", 0),
                    raw_time.get("seconds", 0),
                    tzinfo=UTC,
                ),
            )
            if (day and raw_time is not None)
            else None
        )
        if stamp is not None:
            day = day_of(stamp)
        submissions = list(
            api.google_pages(
                prefix + "/courseWork/" + quote(str(row["id"]), safe="") + "/studentSubmissions",
                "studentSubmissions",
                {"userId": "me"},
            )
        )
        submission = submissions[0] if submissions else {}
        mapped = {"CREATED": "pending", "NEW": "pending", "TURNED_IN": "submitted", "RETURNED": "returned"}
        maximum = Decimal(str(row["maxPoints"])) if row.get("maxPoints", 0) > 0 else None
        batch.items.append(
            Item(
                Table.ASSESSMENTS,
                key,
                Assessment(
                    title=label(row.get("title"), "Coursework"),
                    maximum=maximum,
                    due_date=day,
                    due_at=stamp,
                    submission=mapped.get(submission.get("state"), "unknown"),
                ),
                course,
                safe_link(row.get("alternateLink")),
                day,
            )
        )
        if submission:
            score = submission.get("assignedGrade") if submission.get("state") == "RETURNED" else None
            batch.items.append(
                Item(
                    Table.RESULTS,
                    key,
                    Result(
                        score=score,
                        state="actual" if score is not None else "pending",
                        classification="official",
                    ),
                    course,
                    safe_link(submission.get("alternateLink")),
                    assessment_key=key,
                )
            )
        self._materials(batch, course, key, row.get("materials", []))

    @staticmethod
    def _materials(batch, course, source, materials):
        for index, row in enumerate(materials):
            drive = row.get("driveFile", {}).get("driveFile", {})
            asset = row.get("link") or row.get("youtubeVideo") or row.get("form") or drive
            url = safe_link(asset.get("url") or asset.get("alternateLink") or asset.get("formUrl"))
            batch.items.append(
                Item(
                    Table.MATERIALS,
                    f"{source}:{asset.get('id') or url or index}",
                    Material(
                        title=label(asset.get("title"), "Attachment"),
                        kind="file" if drive else "link",
                        access="unknown" if url else "restricted",
                    ),
                    course,
                    url,
                )
            )
