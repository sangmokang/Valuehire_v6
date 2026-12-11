"""Atomic Golden Sample approval and job close for isolated synthetic staging."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Jsonb

from evaluation.rules import Category, Requirement, Rubric


@dataclass(frozen=True)
class ApprovedJob:
    job_id: UUID
    version_id: UUID
    version: int


def _synthetic_authority_lock(conn: Connection[Any]) -> None:
    ready = conn.execute(
        """SELECT inet_server_addr() IS NULL AND (
               starts_with(current_database(), 'vc_talent_synthetic')
               OR current_database() = 'vc_talent_storage_test'
           )"""
    ).fetchone()
    if not ready or not ready[0]:
        raise PermissionError("ISOLATED_SYNTHETIC_DATABASE_REQUIRED")
    conn.execute("SELECT 1 FROM matching.engine_state WHERE singleton FOR SHARE").fetchone()


def _requirements(
    nodes: tuple[Requirement, ...], version: UUID, parent: str | None = None
) -> Iterator[tuple]:
    for node in nodes:
        if node.category == Category.CONDITIONS:
            kind = "CONDITION"
        elif node.category is not None:
            kind = node.category.value
        else:
            kind = "MANDATORY" if node.mandatory else "PREFERRED"
        yield (
            node.id,
            version,
            parent,
            None if node.op == "LEAF" else node.op,
            kind,
            node.mode,
            node.points,
            Jsonb(node.predicate.model_dump(mode="json")) if node.predicate else None,
            node.source_quote,
        )
        yield from _requirements(node.children, version, node.id)


def approve_job(
    connect: Callable[[], Connection[Any]],
    *,
    approver_id: UUID,
    jd_text: str,
    rubric: Rubric,
    job_id: UUID | None = None,
) -> ApprovedJob:
    """Approve a validated synthetic rubric using a trusted operator connection."""
    approved_rubric = Rubric.model_validate_json(rubric.model_dump_json())
    approved_rubric.validate_source(jd_text)
    snapshot = approved_rubric.model_dump(mode="json")
    jd_hash = hashlib.sha256(jd_text.encode("utf-8")).hexdigest()
    rubric_hash = hashlib.sha256(
        json.dumps(snapshot, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()
    job_id = job_id if job_id is not None else uuid4()
    with connect() as conn, conn.transaction():
        _synthetic_authority_lock(conn)
        conn.execute(
            "INSERT INTO matching.job_ref(id) VALUES(%s) ON CONFLICT (id) DO NOTHING",
            (job_id,),
        )
        conn.execute("SELECT id FROM matching.job_ref WHERE id=%s FOR UPDATE", (job_id,)).fetchone()
        current = conn.execute(
            """SELECT v.id, v.version FROM matching.job_ref j
               JOIN matching.job_version v ON v.id=j.current_job_version_id
               WHERE j.id=%s AND j.active AND v.approved_at <= clock_timestamp()
                 AND v.jd_hash=%s AND v.rubric_hash=%s""",
            (job_id, jd_hash, rubric_hash),
        ).fetchone()
        if current:
            return ApprovedJob(job_id, *current)
        created = conn.execute(
            """INSERT INTO matching.job_version(
                   job_id, version, jd_hash, rubric_hash, approved_by, approved_at, requirement_snapshot
               )
               SELECT %s, COALESCE(max(version), 0) + 1, %s, %s, %s, clock_timestamp(), %s
               FROM matching.job_version WHERE job_id=%s
               RETURNING id, version""",
            (job_id, jd_hash, rubric_hash, str(approver_id), Jsonb(snapshot), job_id),
        ).fetchone()
        if created is None:
            raise RuntimeError("missing approved job")
        version_id, version = created
        with conn.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO matching.requirement (
                       id, job_version_id, parent_id, op, kind, scoring_mode, points, predicate_json, source_quote
                   ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                _requirements(approved_rubric.roots, version_id),
            )
        conn.execute(
            """UPDATE matching.job_ref SET current_job_version_id=%s,active=true,
                      generation=generation+1,updated_at=clock_timestamp() WHERE id=%s""",
            (version_id, job_id),
        )
        conn.execute(
            """INSERT INTO matching.audit(actor_id,action,entity_id,minimal_metadata)
               VALUES(%s,'JOB_VERSION_APPROVED',%s,jsonb_build_object('version',%s::bigint))""",
            (str(approver_id), version_id, version),
        )
        return ApprovedJob(job_id, version_id, version)


def close_job(connect: Callable[[], Connection[Any]], *, job_id: UUID, approver_id: UUID) -> bool:
    with connect() as conn, conn.transaction():
        _synthetic_authority_lock(conn)
        closed = conn.execute(
            """UPDATE matching.job_ref
               SET active=false,generation=generation+1,updated_at=clock_timestamp()
               WHERE id=%s AND active RETURNING id""",
            (job_id,),
        ).fetchone()
        if not closed:
            return False
        conn.execute(
            """INSERT INTO matching.audit(actor_id,action,entity_id) VALUES(%s,'JOB_CLOSED',%s)""",
            (str(approver_id), job_id),
        )
        return True
