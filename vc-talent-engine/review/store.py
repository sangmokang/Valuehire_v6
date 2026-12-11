"""Database boundary for the reviewer backend.

Use a dedicated backend connection with EXECUTE rights on the review functions.
The browser never connects to PostgreSQL.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from uuid import UUID

from psycopg import Connection
from psycopg.rows import dict_row

from .values import Feedback


class ReviewStore:
    def __init__(self, connect: Callable[[], AbstractContextManager[Connection]]):
        self._connect = connect

    def results(self, reviewer: UUID, offset: int, discovery: bool) -> list[dict]:
        with self._connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                "SELECT * FROM matching.review_results(%s, %s, %s)",
                (reviewer, offset, discovery),
            ).fetchall()

    def result(self, reviewer: UUID, result: UUID) -> dict | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT matching.review_result(%s, %s)", (reviewer, result)
            ).fetchone()
            return row[0] if row else None

    def jobs(self, reviewer: UUID) -> list[dict]:
        with self._connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute("SELECT * FROM matching.review_jobs(%s)", (reviewer,)).fetchall()

    def discover(self, reviewer: UUID, job: UUID, query: str, offset: int) -> list[dict]:
        with self._connect() as connection, connection.cursor(row_factory=dict_row) as cursor:
            return cursor.execute(
                "SELECT * FROM matching.discover_profiles(%s, %s, %s, %s)",
                (reviewer, job, query, offset),
            ).fetchall()

    def record(self, reviewer: UUID, result: UUID, feedback: Feedback) -> UUID | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT matching.record_review(%s, %s, %s, %s, %s, %s)",
                (
                    reviewer,
                    result,
                    feedback.verdict,
                    feedback.reason_code,
                    feedback.adjustment,
                    feedback.rationale,
                ),
            ).fetchone()
            return row[0] if row else None
