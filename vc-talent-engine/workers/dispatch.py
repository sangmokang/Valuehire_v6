"""Sampled forward and reverse synthetic staging requests."""

from datetime import datetime
from uuid import UUID

from psycopg import Connection

from retrieval.hybrid import Rank, partition_for_evaluation
from retrieval.identity import evaluation_date
from workers.queue import Queue, RunItem


def create_ranked_run(
    queue: Queue,
    connection: Connection,
    ranks: list[Rank],
    *,
    direction: str,
    trigger: str,
    release_id: UUID,
    input_version_id: UUID,
    now: datetime,
    seed: int,
) -> tuple[UUID, UUID | None]:
    if direction not in {"FORWARD", "REVERSE"}:
        raise ValueError("INVALID_MATCH_DIRECTION")
    forward = direction == "FORWARD"
    as_of = evaluation_date(now)
    if forward:
        profiles = [rank.version_id for rank in ranks]
        eligible = {
            row[0]
            for row in connection.execute(
                """SELECT profile FROM unnest(%s::uuid[]) AS profile
                   WHERE matching.eligible_profile(profile, 'evaluate')""",
                (profiles,),
            )
        }
        ranks = [rank for rank in ranks if rank.version_id in eligible]
    primary, audit = partition_for_evaluation(
        ranks,
        primary=30 if forward else 5,
        audit=5 if forward else 1,
        seed=seed,
    )

    def items(selected: list[Rank], priority: int, reason: str):
        for rank in selected:
            profile, job = (
                (rank.version_id, input_version_id)
                if forward
                else (input_version_id, rank.version_id)
            )
            stage_ranks = {
                name: value
                for name, value in (("vector", rank.vector_rank), ("keyword", rank.keyword_rank))
                if value is not None
            }
            yield RunItem(profile, job, as_of, priority, stage_ranks, reason)

    job_version = input_version_id if forward else None
    run_id = queue.create_run(
        trigger,
        direction,
        release_id,
        items(primary, 20, "PRIMARY"),
        job_version_id=job_version,
    )
    audit_id = None
    if audit:
        audit_id = queue.create_run(
            f"{trigger}:audit",
            direction,
            release_id,
            items(audit, 0, "AUDIT"),
            job_version_id=job_version,
        )
    return run_id, audit_id
