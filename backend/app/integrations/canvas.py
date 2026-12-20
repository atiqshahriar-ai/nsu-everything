from urllib.parse import quote

from app.core.errors import Problem
from app.core.models import Assessment, Material, Message, PublishedGrade, Result
from app.database.store import Table
from app.integrations.base import Batch, Client, Item, SourceCourse, day_of, dt, label, safe_link


class Canvas:
    def __init__(self, http, origin, term_id=None):
        self.http, self.origin = http, origin
        self.term_id = term_id

    @staticmethod
    def _account(api):
        profile = api.json("/api/v1/users/self/profile")
        if (
            not isinstance(profile, dict)
            or type(profile.get("id")) not in {int, str}
            or not str(profile["id"])
        ):
            raise Problem(502, "provider_identity_unavailable")
        return str(profile["id"])

    def current_user(self, token):
        return self._account(Client(self.origin, self.http, token))

    def fetch(self, credential):
        api = Client(self.origin, self.http, credential["access_token"])
        if credential.get("account_id") and self._account(api) != credential["account_id"]:
            raise Problem(409, "provider_account_mismatch")
        result = Batch()
        params = {
            "enrollment_type": "student",
            "state[]": ["available", "completed"],
            "include[]": ["term", "sections", "total_scores"],
            "per_page": 50,
        }
        for course in api.canvas_pages("/api/v1/courses", params):
            key = str(course["id"])
            prefix = "/api/v1/courses/" + quote(key, safe="")
            term = course.get("term") or {}
            sections = course.get("sections") or []
            term_id = term.get("id") or course.get("enrollment_term_id")
            if self.term_id is not None and str(term_id) != str(self.term_id):
                continue
            result.courses.append(
                SourceCourse(
                    key,
                    label(course.get("course_code"), "Course"),
                    label(course.get("name"), "Canvas course"),
                    f"{label(term.get('name'), 'Canvas term')} [{term_id}]" if term_id else None,
                    label(sections[0].get("name"), "Section") if len(sections) == 1 else None,
                    day_of(dt(term.get("start_at"))),
                    day_of(dt(term.get("end_at"))),
                )
            )
            for enrollment in course.get("enrollments") or []:
                final = enrollment.get("computed_final_grade") or (enrollment.get("grades") or {}).get(
                    "final_grade"
                )
                if enrollment.get("enrollment_state") == "completed" and final:
                    result.items.append(
                        Item(
                            Table.COURSE_GRADES,
                            f"{key}:final:{enrollment.get('id', 'student')}",
                            PublishedGrade(grade=label(final, "Final grade"), term=term.get("name")),
                            key,
                            safe_link(f"{self.origin}/courses/{key}/grades"),
                        )
                    )
            for module in api.canvas_pages(prefix + "/modules", {"per_page": 50}, allow=(403, 404)):
                url = f"{self.origin}/courses/{key}/modules#module_{module['id']}"
                result.items.append(
                    Item(
                        Table.MATERIALS,
                        f"{key}:module:{module['id']}",
                        Material(
                            title=label(module.get("name"), "Module"),
                            kind="module",
                            access="restricted" if module.get("state") == "locked" else "unknown",
                        ),
                        key,
                        safe_link(url),
                    )
                )
                module_id = quote(str(module["id"]), safe="")
                items_path = f"{prefix}/modules/{module_id}/items"
                for item in api.canvas_pages(items_path, {"per_page": 50}, allow=(403, 404)):
                    restricted = module.get("state") == "locked" or item.get("locked_for_user")
                    url = safe_link(item.get("html_url"))
                    result.items.append(
                        Item(
                            Table.MATERIALS,
                            f"{key}:module:{module_id}:item:{item['id']}",
                            Material(
                                title=label(item.get("title"), "Module item"),
                                kind="file" if item.get("type") == "File" else "link" if url else "other",
                                access="restricted" if restricted else "unknown",
                            ),
                            key,
                            url,
                        )
                    )
            for file in api.canvas_pages(prefix + "/files", {"per_page": 50}, allow=(403, 404)):
                # Link to the authenticated Canvas UI. File API download URLs can carry verifier secrets.
                url = f"{self.origin}/courses/{key}/files/{file['id']}"
                result.items.append(
                    Item(
                        Table.MATERIALS,
                        f"{key}:file:{file['id']}",
                        Material(
                            title=label(file.get("display_name"), "File"),
                            kind="file",
                            access="restricted" if file.get("locked_for_user") else "unknown",
                        ),
                        key,
                        safe_link(url),
                    )
                )
            for assignment in api.canvas_pages(
                prefix + "/assignments", {"include[]": "submission", "per_page": 50}
            ):
                self._assignment(result, key, assignment)
            for row in api.canvas_pages(
                "/api/v1/announcements",
                {"context_codes[]": f"course_{key}", "per_page": 50},
                allow=(403, 404),
            ):
                stamp = dt(row.get("posted_at"))
                result.items.append(
                    Item(
                        Table.MESSAGES,
                        f"{key}:announcement:{row['id']}",
                        Message(
                            title=label(row.get("title"), "Canvas announcement"),
                            body=row.get("message", "")[:12000],
                            kind="announcement",
                            received_at=stamp,
                        ),
                        key,
                        safe_link(row.get("html_url")),
                        day_of(stamp),
                    )
                )
        return result

    @staticmethod
    def _assignment(result, course, row):
        key = f"{course}:assignment:{row['id']}"
        stamp = dt(row.get("due_at"))
        day = day_of(stamp)
        submission = row.get("submission") or {}
        state = {"unsubmitted": "pending", "submitted": "submitted", "graded": "returned"}
        points = row.get("points_possible")
        url = safe_link(row.get("html_url"))
        result.items.append(
            Item(
                Table.ASSESSMENTS,
                key,
                Assessment(
                    title=label(row.get("name"), "Assignment"),
                    maximum=points if points and points > 0 else None,
                    due_date=day,
                    due_at=stamp,
                    submission=state.get(submission.get("workflow_state"), "unknown"),
                ),
                course,
                url,
                day,
            )
        )
        if submission:
            score = submission.get("score")
            result.items.append(
                Item(
                    Table.RESULTS,
                    key,
                    Result(
                        score=score,
                        state="actual" if score is not None else "pending",
                        classification="official",
                    ),
                    course,
                    url,
                    assessment_key=key,
                )
            )
