"""Strict preview and canonical mapping for authorized RDS3 exports."""

import csv
import json
from datetime import datetime
from io import StringIO
from typing import Literal
from uuid import UUID

from app.core.config import DHAKA
from app.core.errors import Problem
from app.core.models import Attendance, History, HistoryOverview, Model, Text
from app.database.store import Table
from psycopg import sql
from pydantic import Field, ValidationError, model_validator


class AttendanceImport(Model):
    external_id: Text
    course_id: UUID
    session: Attendance


class HistoryImport(Model):
    external_id: Text
    course_id: UUID | None = None
    result: History


class OverviewImport(Model):
    external_id: Text
    result: HistoryOverview


class BulkImport(Model):
    authorized: Literal[True]
    attendance: list[AttendanceImport] = Field(default_factory=list, max_length=500)
    history: list[HistoryImport] = Field(default_factory=list, max_length=150)
    overviews: list[OverviewImport] = Field(default_factory=list, max_length=50)

    @model_validator(mode="after")
    def unique_source_ids(self):
        for items in (self.attendance, self.history, self.overviews):
            if len({item.external_id for item in items}) != len(items):
                raise ValueError("Duplicate import source IDs")
        if not (self.attendance or self.history or self.overviews):
            raise ValueError("Empty import")
        return self


Kind = Literal["attendance", "history", "overviews"]
FAMILIES = {
    "attendance": (Table.ATTENDANCE, AttendanceImport, "session", "day"),
    "history": (Table.HISTORY, HistoryImport, "result", "completed_on"),
    "overviews": (Table.HISTORY_OVERVIEWS, OverviewImport, "result", "as_of"),
}
FIELDS = {
    "kind",
    "external_id",
    "course_code",
    "term",
    "day",
    "status",
    "eligible",
    "title",
    "credits",
    "grade",
    "gpa",
    "cgpa",
}


class MappingChoice(Model):
    source_code: Text
    source_term: Text
    course_id: UUID


class PreviewInput(Model):
    format: Literal["json", "csv"]
    content: str = Field(min_length=1, max_length=520000)
    mappings: list[MappingChoice] = Field(default_factory=list, max_length=200)


class PreviewRow(Model):
    row: int
    kind: Kind
    external_id: str
    course_code: str
    term: str
    target: str | None = None
    state: Literal["ready", "duplicate", "invalid", "mapping_required", "conflict"]
    errors: list[str] = Field(default_factory=list)


class ImportPreview(Model):
    rows: list[PreviewRow]
    payload: BulkImport | None


def _csv_rows(content):
    parser = csv.DictReader(StringIO(content))
    header = parser.fieldnames or []
    if (
        not {"kind", "external_id", "day"}.issubset(header)
        or set(header) - FIELDS
        or len(set(header)) != len(header)
    ):
        raise Problem(422, "invalid_import_csv_header")
    for index, row in enumerate(parser, start=2):
        kind = row.get("kind")
        if None in row or kind not in FAMILIES:
            raise Problem(422, f"invalid_import_csv_row_{index}")
        day, term, course = row.get("day"), row.get("term"), row.get("course_code")
        raw = {"external_id": row.get("external_id"), "course_code": course, "term": term}
        if kind == "attendance":
            raw["session"] = {
                "day": day,
                "status": row.get("status"),
                "eligible": row.get("eligible") or True,
            }
        elif kind == "history":
            raw["result"] = {
                "course_key": course,
                "title": row.get("title"),
                "term": term,
                "completed_on": day,
                "credits": row.get("credits"),
                "grade": row.get("grade"),
            }
        else:
            raw["result"] = {
                "term": term or None,
                "as_of": day,
                "credits": row.get("credits"),
                "gpa": row.get("gpa") or None,
                "cgpa": row.get("cgpa") or None,
                "classification": "authorized_import",
            }
        yield index, kind, raw


def _json_rows(content):
    parsed = json.loads(content)
    if not isinstance(parsed, dict) or parsed.keys() - {*FAMILIES, "authorized"}:
        raise Problem(422, "invalid_import_json_shape")
    index = 0
    for kind in FAMILIES:
        rows = parsed.get(kind, [])
        if not isinstance(rows, list):
            raise Problem(422, "invalid_import_json_shape")
        for row in rows:
            index += 1
            yield index, kind, row if isinstance(row, dict) else {}


def _existing(store, table, connection_id, external_id):
    return (
        store.one(
            sql.SQL(
                "SELECT course_id,occurred_on FROM nsu.{} WHERE owner_id=%s AND connection_id=%s AND source_id=%s"
            ).format(sql.Identifier(table.value)),
            (store.owner, connection_id, "import:" + external_id),
        )
        if connection_id
        else None
    )


def ensure_import_identity(store, table, connection_id, external_id, course_id, day):
    record = _existing(store, table, connection_id, external_id)
    if record and (record["course_id"] != course_id or record["occurred_on"] != day):
        raise Problem(409, "import_identity_conflict")
    return record is not None


def _key(code, term):
    return (code.casefold(), term.casefold())


def preview(store, payload):
    store.profile()
    courses = {}
    for row in store.all(
        """SELECT c.id,c.code,c.title,t.label FROM nsu.courses c JOIN nsu.terms t
      ON (c.owner_id,c.term_id)=(t.owner_id,t.id) WHERE c.owner_id=%s ORDER BY c.id LIMIT 1001""",
        (store.owner,),
    ):
        courses[row["id"]] = row
    choices = {}
    for choice in payload.mappings:
        pair = _key(choice.source_code, choice.source_term)
        if choice.course_id not in courses:
            raise Problem(404, "record_not_found")
        if pair in choices:
            raise Problem(422, "duplicate_import_mapping")
        choices[pair] = choice.course_id
    connection = store.one(
        "SELECT id FROM nsu.connections WHERE owner_id=%s AND provider='rds3'", (store.owner,)
    )
    connection_id = connection["id"] if connection else None
    output = []
    normalized = {kind: [] for kind in FAMILIES}
    seen = set()
    try:
        source = _csv_rows if payload.format == "csv" else _json_rows
        for index, kind, raw in source(payload.content.removeprefix("\ufeff")):
            if len(output) >= 700:
                raise Problem(413, "too_many_import_rows")
            table, model, value_key, date_key = FAMILIES[kind]
            value = raw.get(value_key)
            allowed = {"external_id", value_key, "course_id", "course_code", "term"}
            code = raw.get("course_code") or (value.get("course_key") if isinstance(value, dict) else None)
            term = raw.get("term") or (value.get("term") if isinstance(value, dict) else None)
            external = raw.get("external_id")
            response = PreviewRow(
                row=index,
                kind=kind,
                external_id=str(external or "")[:240],
                course_code=str(code or "")[:240],
                term=str(term or "")[:240],
                state="ready",
            )
            output.append(response)
            if (
                not isinstance(external, str)
                or not external.strip()
                or len(external) > 240
                or not isinstance(value, dict)
            ):
                response.state, response.errors = "invalid", ["missing_external_id_or_record"]
                continue
            key = kind, external.strip()
            if key in seen or raw.keys() - allowed:
                response.state = "invalid"
                response.errors = ["duplicate_source_id" if key in seen else "unexpected_row_fields"]
                continue
            seen.add(key)
            candidate = {"external_id": external, value_key: value}
            target = None
            if kind != "overviews":
                if code and term and isinstance(code, str) and isinstance(term, str):
                    target = choices.get(_key(code.strip(), term.strip()))
                if target is None and isinstance(raw.get("course_id"), str):
                    try:
                        target = UUID(raw["course_id"])
                    except ValueError:
                        response.state, response.errors = "invalid", ["invalid_course_id"]
                        continue
                if target not in courses:
                    response.state, response.errors = "mapping_required", ["choose_owned_course_and_term"]
                    continue
                course = courses[target]
                response.target = f"{course['code']} · {course['label']}"
                candidate["course_id"] = target
            try:
                parsed = model.model_validate(candidate)
                domain = getattr(parsed, value_key)
                date = getattr(domain, date_key)
                if kind == "attendance" and date > datetime.now(DHAKA).date() and domain.status != "upcoming":
                    response.state, response.errors = "invalid", ["future_session_requires_upcoming_status"]
                    continue
                if ensure_import_identity(store, table, connection_id, parsed.external_id, target, date):
                    response.state = "duplicate"
            except ValidationError as error:
                response.state = "invalid"
                response.errors = [
                    ".".join(str(part) for part in entry["loc"]) + ": " + entry["type"]
                    for entry in error.errors(include_input=False, include_url=False)
                ][:8]
                continue
            except Problem as error:
                response.state, response.errors = "conflict", [error.code]
                continue
            normalized[kind].append(parsed)
    except (csv.Error, json.JSONDecodeError, RecursionError):
        raise Problem(422, "invalid_import_file") from None
    if not output:
        raise Problem(422, "empty_import")
    result = None
    if all(row.state in {"ready", "duplicate"} for row in output):
        try:
            result = BulkImport(authorized=True, **normalized)
        except ValidationError:
            raise Problem(422, "import_family_row_limit") from None
    return ImportPreview(rows=output, payload=result)
