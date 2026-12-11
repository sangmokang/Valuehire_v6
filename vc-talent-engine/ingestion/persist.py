"""Publish one authorized synthetic source document into the isolated staging DB."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

from adapters.db import synthetic_connection
from ingestion.grant_gate import ProcessingGrant
from ingestion.parser import ParseError, RecordMapping, parse_document
from ingestion.segment import SEGMENT_VERSION, EvidenceSegment, segment_evidence

PREPROCESS_VERSION = SEGMENT_VERSION
PURPOSE = "talent_matching"


@dataclass(frozen=True, slots=True)
class _Authority:
    candidate: UUID
    generation: int
    scope_hash: str
    source_epoch: int
    source_ref: str
    source_hash: str
    grant: ProcessingGrant


def _authority(conn, source_record: UUID, grant_id: UUID) -> _Authority:
    # Follow the worker/sync lock order so a direct revocation can serialize with publication.
    engine = conn.execute(
        """SELECT er.state FROM matching.engine_state s
           JOIN matching.engine_release er ON er.id = s.active_release_id
           WHERE s.singleton AND s.journal_healthy
             AND s.journal_verified_at > clock_timestamp() - interval '5 minutes'
           FOR SHARE OF s, er"""
    ).fetchone()
    if engine is None or engine[0] != "APPROVED":
        raise PermissionError("INGEST_AUTHORITY_UNAVAILABLE")

    owner = conn.execute(
        """SELECT c.id, c.generation FROM matching.candidate_ref c
           JOIN matching.source_record sr ON sr.candidate_id = c.id
           WHERE sr.id = %s AND c.active AND c.processing_allowed AND c.tombstoned_at IS NULL
             AND c.processing_expires_at > clock_timestamp()
           FOR UPDATE OF c""",
        (source_record,),
    ).fetchone()
    if owner is None:
        raise PermissionError("INGEST_AUTHORITY_UNAVAILABLE")
    candidate, generation = owner

    scope = conn.execute(
        """SELECT ss.scope_hash, ss.source_epoch FROM matching.source_state ss
           JOIN matching.source_record sr ON sr.source = ss.source
           WHERE sr.id = %s AND sr.candidate_id = %s AND ss.health <> 'BLOCKED'
             AND ss.last_id_snapshot_success > clock_timestamp() - interval '75 minutes'
             AND ss.last_content_snapshot_success > clock_timestamp() - interval '26 hours'
             AND (NOT ss.poll_trusted
                  OR ss.last_poll_success > clock_timestamp() - interval '10 minutes')
           FOR SHARE OF ss""",
        (source_record, candidate),
    ).fetchone()
    if scope is None:
        raise PermissionError("INGEST_AUTHORITY_UNAVAILABLE")

    source = conn.execute(
        """SELECT sr.source_ref, sr.current_hash FROM matching.source_record sr
           WHERE sr.id = %s AND sr.candidate_id = %s AND sr.revoked_at IS NULL
             AND NOT EXISTS (
                 SELECT 1 FROM matching.revocation v
                 WHERE v.subject_hmac = sr.subject_hmac
                   AND v.identity_key_version = sr.identity_key_version
                   AND v.scope IN ('subject', 'source:' || sr.source)
                   AND v.operation = 'REVOKE' AND v.effective_at <= clock_timestamp()
                   AND NOT EXISTS (
                       SELECT 1 FROM matching.revocation newer
                       WHERE newer.subject_hmac = v.subject_hmac
                         AND newer.identity_key_version = v.identity_key_version
                         AND newer.scope = v.scope AND newer.generation > v.generation
                         AND newer.effective_at <= clock_timestamp()
                   )
             )
           FOR SHARE OF sr""",
        (source_record, candidate),
    ).fetchone()
    if source is None or not re.fullmatch(r"[0-9a-f]{64}", source[1]):
        raise PermissionError("INGEST_AUTHORITY_UNAVAILABLE")

    if conn.execute(
        "SELECT 1 FROM matching.source_record WHERE candidate_id = %s AND id <> %s LIMIT 1",
        (candidate, source_record),
    ).fetchone():
        raise ParseError("MULTISOURCE_REBUILD_REQUIRED")

    row = conn.execute(
        """SELECT purpose, allowed_ops, legal_basis_ref, verified_by,
                  valid_from, valid_to, retention_until, version, revoked_at
           FROM matching.processing_grant g
           WHERE g.id = %s AND g.source_record_id = %s AND g.purpose = %s
             AND 'parse' = ANY(g.allowed_ops)
             AND g.valid_from <= clock_timestamp() AND g.valid_to > clock_timestamp()
             AND g.retention_until > clock_timestamp() AND g.revoked_at IS NULL
             AND NOT EXISTS (
                 SELECT 1 FROM matching.processing_grant newer
                 WHERE newer.source_record_id = g.source_record_id
                   AND newer.purpose = g.purpose AND newer.version > g.version
             )
           FOR SHARE OF g""",
        (grant_id, source_record, PURPOSE),
    ).fetchone()
    if row is None:
        raise PermissionError("INGEST_AUTHORITY_UNAVAILABLE")
    grant = ProcessingGrant(str(source_record), row[0], frozenset(row[1]), *row[2:])
    return _Authority(candidate, generation, *scope, *source, grant)


def _evidence_values(segment: EvidenceSegment) -> tuple:
    return (
        segment.local_id,
        segment.section_id,
        segment.seq_no,
        segment.kind,
        segment.canonical_text,
        segment.page,
        segment.block,
        segment.raw_start,
        segment.raw_end,
    )


def ingest_synthetic_document(
    dsn: str,
    path: Path,
    *,
    source_record_id: UUID,
    grant_id: UUID,
    mapping: RecordMapping | None = None,
    detailed: bool = False,
    approved_names: Iterable[str] = (),
) -> UUID:
    """Use the fixture DB owner role for single-source synthetic staging only."""
    with synthetic_connection(dsn) as conn:
        before = _authority(conn, source_record_id, grant_id)
    if mapping is not None and mapping.identity_value != before.source_ref:
        raise PermissionError("SOURCE_IDENTITY_MISMATCH")

    document = parse_document(
        path,
        source_record_id=str(source_record_id),
        grant=before.grant,
        purpose=PURPOSE,
        mapping=mapping,
        expected_content_hash=before.source_hash,
    )
    proposed_id = uuid4()
    evidence = segment_evidence(document, str(proposed_id), approved_names=approved_names)
    quality = (
        "PARSE_REVIEW"
        if document.quality_flags or not evidence
        else ("DETAIL" if detailed else "BASIC")
    )
    fingerprint = sha256(
        f"{source_record_id}:{grant_id}:{before.grant.version}".encode()
    ).hexdigest()
    evidence_values = [_evidence_values(segment) for segment in evidence]

    with synthetic_connection(dsn) as conn:
        authority = _authority(conn, source_record_id, grant_id)
        if authority != before:
            raise PermissionError("INGEST_AUTHORITY_CHANGED")

        version_key = (
            authority.candidate,
            document.content_hash,
            document.parser_version,
            PREPROCESS_VERSION,
            fingerprint,
        )
        created = conn.execute(
            """INSERT INTO matching.profile_version
                 (id,candidate_id,content_hash,parser_version,preprocess_version,grant_fingerprint,quality)
               VALUES (%s,%s,%s,%s,%s,%s,%s)
               ON CONFLICT (candidate_id,content_hash,parser_version,preprocess_version,grant_fingerprint)
               DO NOTHING RETURNING id""",
            (proposed_id, *version_key, quality),
        ).fetchone()
        profile_id = proposed_id
        if created:
            conn.execute(
                """INSERT INTO matching.profile_source
                     (profile_version_id,candidate_id,source_record_id,grant_id,source_content_hash)
                   VALUES (%s,%s,%s,%s,%s)""",
                (
                    profile_id,
                    authority.candidate,
                    source_record_id,
                    grant_id,
                    document.content_hash,
                ),
            )
            with conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO matching.evidence
                         (id,profile_version_id,source_record_id,local_id,section_id,seq_no,kind,
                          canonical_text,page,block,raw_start,raw_end)
                       VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)""",
                    [
                        (segment.id, profile_id, source_record_id, *values)
                        for segment, values in zip(evidence, evidence_values, strict=True)
                    ],
                )
            conn.execute(
                """INSERT INTO matching.structured_profile
                     (profile_version_id,structure_digest,career_spans_json,quality_flags)
                   VALUES (%s,%s,'[]',%s)""",
                (profile_id, f"ingestion:{PREPROCESS_VERSION}", list(document.quality_flags)),
            )
        else:
            profile_id, existing_quality = conn.execute(
                """SELECT id, quality FROM matching.profile_version
                   WHERE (candidate_id,content_hash,parser_version,preprocess_version,grant_fingerprint)
                           = (%s,%s,%s,%s,%s)""",
                version_key,
            ).fetchone()
            stored_evidence = conn.execute(
                """SELECT local_id,section_id,seq_no,kind,canonical_text,page,block,raw_start,raw_end
                   FROM matching.evidence WHERE profile_version_id = %s ORDER BY seq_no""",
                (profile_id,),
            ).fetchall()
            if existing_quality != quality or stored_evidence != evidence_values:
                raise ParseError("PREPROCESS_VERSION_MISMATCH")

        conn.execute(
            """UPDATE matching.candidate_ref SET current_profile_version_id = %s,
                   generation = generation + 1, updated_at = clock_timestamp()
               WHERE id = %s AND current_profile_version_id IS DISTINCT FROM %s""",
            (profile_id, authority.candidate, profile_id),
        )
        if not conn.execute(
            "SELECT matching.eligible_profile(%s, 'parse')", (profile_id,)
        ).fetchone()[0]:
            raise PermissionError("INGEST_AUTHORITY_UNAVAILABLE")
    return profile_id
