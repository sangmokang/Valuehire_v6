"""Short PostgreSQL transactions for the synthetic evaluation queue."""

from __future__ import annotations

import random
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from typing import Any, Literal
from uuid import UUID

from psycopg import Connection
from psycopg.errors import DeadlockDetected, SerializationFailure
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class RunItem:
    profile_version_id: UUID
    job_version_id: UUID
    as_of_date: date
    priority: int = 0
    stage_ranks: dict[str, int] = field(default_factory=dict)
    reason_code: str | None = None


@dataclass(frozen=True)
class Lease:
    id: UUID
    lease_token: UUID
    logical_key: str
    candidate_id: UUID
    profile_version_id: UUID
    job_version_id: UUID
    release_id: UUID
    as_of_date: date
    attempts: int


@dataclass(frozen=True)
class Completion:
    score_min: int
    score_max: int
    condition_min: int
    condition_max: int
    status: str
    evidence: dict[str, Any]


class Queue:
    def __init__(self, connect: Callable[[], Connection[Any]]) -> None:
        self._connect = connect

    def create_run(
        self,
        trigger: str,
        direction: Literal["FORWARD", "REVERSE"],
        release_id: UUID,
        items: Iterable[RunItem],
        *,
        job_version_id: UUID | None = None,
    ) -> UUID:
        ordered = sorted(
            items, key=lambda item: (item.profile_version_id, item.job_version_id, item.as_of_date)
        )
        for attempt in range(3):
            try:
                return self._create_run(trigger, direction, release_id, ordered, job_version_id)
            except (DeadlockDetected, SerializationFailure):
                if attempt == 2:
                    raise
                time.sleep(random.uniform(0.01, 0.03) * (attempt + 1))
        raise AssertionError("unreachable")

    def _create_run(
        self,
        trigger: str,
        direction: str,
        release_id: UUID,
        items: list[RunItem],
        job_version_id: UUID | None,
    ) -> UUID:
        with self._connect() as conn, conn.transaction():
            run_id = conn.execute(
                "SELECT matching.open_run(%s, %s, %s, %s)",
                (trigger, direction, release_id, job_version_id),
            ).fetchone()[0]
            for item in items:
                conn.execute(
                    "SELECT matching.subscribe(%s, %s, %s, %s, %s::smallint, %s, %s)",
                    (
                        run_id,
                        item.profile_version_id,
                        item.job_version_id,
                        item.as_of_date,
                        item.priority,
                        Jsonb(item.stage_ranks),
                        item.reason_code,
                    ),
                )
            conn.execute("SELECT matching.seal_run(%s)", (run_id,))
        return run_id

    def claim(self, *, lease_seconds: int = 180) -> Lease | None:
        with self._connect() as conn, conn.cursor(row_factory=dict_row) as cursor:
            row = cursor.execute(
                """
                SELECT id, lease_token, logical_key, candidate_id, profile_version_id,
                       job_version_id, release_id, as_of_date, attempts
                FROM matching.claim_task(%s)
                """,
                (lease_seconds,),
            ).fetchone()
        return Lease(**row) if row else None

    def heartbeat(self, lease: Lease) -> bool:
        with self._connect() as conn:
            return conn.execute(
                "SELECT matching.heartbeat(%s, %s)", (lease.id, lease.lease_token)
            ).fetchone()[0]

    def task_input(self, lease: Lease) -> dict[str, Any] | None:
        with self._connect() as conn:
            return conn.execute(
                "SELECT matching.task_input(%s, %s)", (lease.id, lease.lease_token)
            ).fetchone()[0]

    def complete(self, lease: Lease, completion: Completion) -> str:
        with self._connect() as conn:
            return conn.execute(
                "SELECT matching.complete_task(%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    lease.id,
                    lease.lease_token,
                    completion.score_min,
                    completion.score_max,
                    completion.condition_min,
                    completion.condition_max,
                    completion.status,
                    Jsonb(completion.evidence),
                ),
            ).fetchone()[0]

    def fail(self, lease: Lease, *, error_code: str, retryable: bool) -> str:
        with self._connect() as conn:
            return conn.execute(
                "SELECT matching.fail_task(%s, %s, %s, %s)",
                (lease.id, lease.lease_token, error_code, retryable),
            ).fetchone()[0]

    def sweep(self, *, limit: int = 100) -> int:
        if not 1 <= limit <= 1_000:
            raise ValueError("sweep limit must be between 1 and 1000")
        for count in range(limit):
            with self._connect() as conn:
                if not conn.execute("SELECT matching.sweep_task()").fetchone()[0]:
                    return count
        return limit
