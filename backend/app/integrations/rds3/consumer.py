"""Read the stored mock v1 snapshot using only the Python standard library."""

import argparse
import json
from http.client import HTTPConnection, HTTPException

LIMIT = 1024 * 1024


def validate(payload):
    if not isinstance(payload, dict) or payload.get("source") != "mock" or "snapshot" not in payload:
        raise ValueError("Expected a mock snapshot envelope")
    doc = payload["snapshot"]
    if doc is None:
        return None
    if (
        not isinstance(doc, dict)
        or doc.get("source") != "mock"
        or type(doc.get("version")) is not int
        or doc["version"] != 1
        or not isinstance(doc.get("courses"), list)
        or not isinstance(doc.get("attendance"), list)
    ):
        raise ValueError("Expected a mock v1 document")

    pending = set()
    for course in doc["courses"]:
        if not isinstance(course, dict) or any(
            not isinstance(course.get(k), str) or not course[k].strip()
            for k in ("course_id", "code", "title")
        ):
            raise ValueError("Invalid course")
        key = course["course_id"]
        if key != key.strip() or key in pending:
            raise ValueError("Invalid or duplicate course ID")
        pending.add(key)
    for row in doc["attendance"]:
        if not isinstance(row, dict):
            raise ValueError("Invalid summary")
        key = row.get("course_id")
        a, h = row.get("attended"), row.get("held")
        if not isinstance(key, str) or key not in pending:
            raise ValueError("Unknown or repeated attendance ID")
        if type(a) is not int or type(h) is not int or not 0 <= a <= h:
            raise ValueError("Invalid attendance counts")
        pending.remove(key)
    if pending:
        raise ValueError("Missing attendance")
    return doc


def read_snapshot(port=3000):
    connection = HTTPConnection("127.0.0.1", port, timeout=5)
    try:
        connection.request("GET", "/api/v1/snapshot")
        response = connection.getresponse()
        if response.status != 200 or response.headers.get_content_type() != "application/json":
            raise ValueError(f"Expected JSON with HTTP 200, received HTTP {response.status}")
        body = response.read(LIMIT + 1)
        if len(body) > LIMIT:
            raise ValueError("Snapshot exceeds 1 MiB")
        return validate(json.loads(body))
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=3000)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    try:
        snapshot = read_snapshot(args.port)
    except (OSError, HTTPException, ValueError, RecursionError) as exc:
        parser.exit(1, f"Snapshot unavailable: {exc}\n")
    print(json.dumps({"source": "mock", "snapshot": snapshot}))
