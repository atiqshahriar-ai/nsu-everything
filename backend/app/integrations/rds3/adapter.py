from typing import Protocol

from app.core.errors import Retryable
from app.core.models import Summary
from app.database.store import Table
from app.integrations.base import Batch, Item, SourceCourse
from app.integrations.rds3.consumer import read_snapshot


class ApprovedRDS3(Protocol):
    """Future institution-approved read-only data access."""

    def fetch(self, credential: dict) -> Batch: ...


class LoopbackRDS3:
    def __init__(self, port):
        self.port = port

    def fetch(self, credential):
        from http.client import HTTPException

        try:
            snapshot = read_snapshot(self.port)
        except (OSError, HTTPException, ValueError, RecursionError):
            raise Retryable("rds3_mock_unavailable") from None
        if snapshot is None:
            return Batch()
        summaries = [
            Item(
                Table.SUMMARIES,
                row["course_id"],
                Summary(attended=row["attended"], held=row["held"]),
                row["course_id"],
            )
            for row in snapshot["attendance"]
        ]
        return Batch(
            [
                SourceCourse(row["course_id"], row["code"], row["title"], "RDS3 mock · unassigned")
                for row in snapshot["courses"]
            ],
            summaries,
            replace_mock=True,
        )
