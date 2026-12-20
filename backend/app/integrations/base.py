from dataclasses import dataclass, field
from datetime import date, datetime
from time import monotonic
from typing import Protocol
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.core.config import DHAKA
from app.core.errors import Problem, Retryable
from app.core.models import Model
from app.database.store import Table


@dataclass
class SourceCourse:
    key: str
    code: str
    title: str
    term: str | None = None
    section: str | None = None
    starts_on: date | None = None
    ends_on: date | None = None


@dataclass
class Item:
    table: Table
    key: str
    value: Model
    course_key: str | None = None
    url: str | None = None
    day: date | None = None
    assessment_key: str | None = None


@dataclass
class Batch:
    courses: list[SourceCourse] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    cursor: str | None = None
    replace_mock: bool = False


class Connector(Protocol):
    def fetch(self, credential: dict) -> Batch: ...


def dt(value):
    if not value:
        return None
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Provider timestamp lacks offset")
    return stamp


def day_of(stamp):
    return stamp.astimezone(DHAKA).date() if stamp else None


def label(value, fallback):
    return str(value or fallback).strip()[:240] or fallback


def safe_link(url):
    if isinstance(url, str) and len(url) <= 2048 and not any(ord(char) < 32 for char in url):
        parsed = urlsplit(url)
        if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password:
            anchor = parsed.fragment.removeprefix("module_")
            fragment = parsed.fragment if parsed.fragment.startswith("module_") and anchor.isdecimal() else ""
            return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, "", fragment))
    return None


class Client:
    def __init__(self, origin, client, token=None):
        self.origin = origin.rstrip("/")
        self.client = client
        self.token = token
        self.remaining = 360
        self.deadline = monotonic() + 200

    def request(self, path, *, method="GET", params=None, data=None, allow=()):
        if path.startswith("/"):
            url = self.origin + path
        else:
            url = path
        parsed, allowed = urlsplit(url), urlsplit(self.origin)
        if (parsed.scheme, parsed.netloc) != (allowed.scheme, allowed.netloc) or parsed.fragment:
            raise Problem(502, "unsafe_provider_link")
        if monotonic() > self.deadline:
            raise Retryable("provider_deadline")
        self.remaining -= 1
        if self.remaining < 0:
            raise Problem(502, "provider_page_limit")
        headers = {"Authorization": f"Bearer {self.token}"} if self.token else None
        try:
            with self.client.stream(method, url, params=params, data=data, headers=headers) as response:
                status = response.status_code
                if status == 403 and (
                    response.headers.get("retry-after")
                    or response.headers.get("x-rate-limit-remaining", "").strip() in {"0", "0.0"}
                ):
                    raise Retryable("provider_rate_limit", retry_delay(response))
                if status in allow:
                    return None, response
                if status == 401:
                    raise Problem(409, "provider_expired")
                if status == 403:
                    try:
                        err_body = response.read().decode("utf-8", "replace")
                    except Exception:
                        err_body = ""
                    if "@ClassroomApiDisabled" in err_body:
                        raise Problem(409, "classroom_api_disabled")
                    raise Problem(409, "provider_blocked")
                if status == 429 or status >= 500:
                    raise Retryable(
                        "provider_rate_limit" if status == 429 else "provider_unavailable",
                        retry_delay(response),
                    )
                if not 200 <= status < 300:
                    raise Problem(502, "provider_response_error")
                if status == 204:
                    return {}, response
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    if monotonic() > self.deadline:
                        raise Retryable("provider_deadline")
                    chunks.extend(chunk)
                    if len(chunks) > 6 * 1024 * 1024:
                        raise Problem(502, "provider_response_too_large")
                import json

                return json.loads(chunks), response
        except httpx.TransportError:
            raise Retryable("provider_unavailable") from None

    def json(self, path, **kwargs):
        return self.request(path, **kwargs)[0]

    def google_pages(self, path, key, params=None):
        params = dict(params or {})
        for _ in range(40):
            doc = self.json(path, params=params)
            yield from doc.get(key, [])
            token = doc.get("nextPageToken")
            if not token:
                return
            if token == params.get("pageToken"):
                break
            params["pageToken"] = token
        raise Problem(502, "provider_page_limit")

    def canvas_pages(self, path, params=None, *, allow=()):
        for _ in range(40):
            doc, response = self.request(path, params=params, allow=allow)
            if doc is None:
                return
            if not isinstance(doc, list):
                raise Problem(502, "provider_schema_error")
            yield from doc
            next_url = response.links.get("next", {}).get("url")
            if not next_url:
                return
            path = next_url
            params = None
        raise Problem(502, "provider_page_limit")


def retry_delay(response):
    from datetime import UTC
    from email.utils import parsedate_to_datetime

    value = response.headers.get("retry-after", "")
    if value.isdecimal():
        return min(int(value), 3600)
    if value:
        try:
            return max(0, min(3600, int((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds())))
        except (ValueError, TypeError, OverflowError):
            pass
    return 0
