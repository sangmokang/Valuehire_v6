"""Populate a dedicated synthetic DB and exercise exact retrieval at known scale."""

import argparse
import json
import os
from dataclasses import dataclass
from hashlib import sha256
from time import perf_counter
from uuid import uuid4

from pgvector import Vector
from pgvector.psycopg import register_vector
from psycopg.types.json import Jsonb

from adapters.db import synthetic_connection
from benchmark.fixtures import JOB_TEXT, evidence, rubric
from retrieval.hybrid import KEYWORD_EVIDENCE, VECTOR_CANDIDATES, forward, reverse

DIGEST = sha256(b"synthetic-embedding-v1").hexdigest()
TEMPLATE = "synthetic-embedding-v1"
PREPROCESS = "synthetic-text-v1"
QUERY = [1.0] + [0.0] * 1023


@dataclass(frozen=True)
class DemoVectors:
    query: list[float]
    positive: list[float]
    near: list[float]
    far: list[float]
    digest: str


def _digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def seed(connection, size: int, *, vectors: DemoVectors | None = None, manifest=None):
    """This loader accepts only the deterministic fixture arguments."""
    if not 2 <= size <= 29_000:
        raise ValueError("INVALID_SYNTHETIC_SIZE")
    if vectors is None:
        vectors = DemoVectors(
            QUERY,
            QUERY,
            [0.7, 0.7] + [0.0] * 1022,
            [0.0, 1.0] + [0.0] * 1022,
            DIGEST,
        )
    if manifest is None:
        manifest = {"stage": "synthetic", "embedding": vectors.digest}
    manifest_digest = _digest(json.dumps(manifest, sort_keys=True, separators=(",", ":")))
    job, job_version, release = uuid4(), uuid4(), uuid4()
    approved = rubric()
    rubric_json = approved.model_dump_json()
    with connection.transaction():
        connection.execute("SET LOCAL search_path = pg_catalog, extensions")
        register_vector(connection)
        existing = connection.execute(
            "SELECT active_release_id FROM matching.engine_state WHERE singleton FOR UPDATE"
        ).fetchone()[0]
        if existing is not None:
            raise ValueError("EMPTY_SYNTHETIC_DATABASE_REQUIRED")
        connection.execute(
            """INSERT INTO matching.engine_release(id, manifest_digest, manifest, state, approved_at)
               VALUES (%s,%s,%s,'APPROVED',statement_timestamp())""",
            (release, manifest_digest, Jsonb(manifest)),
        )
        connection.execute(
            """UPDATE matching.engine_state
               SET active_release_id=%s,journal_healthy=true,journal_verified_at=clock_timestamp()
               WHERE singleton""",
            (release,),
        )
        connection.execute(
            """INSERT INTO matching.source_state
                 (source,scope_hash,health,last_id_snapshot_success,last_content_snapshot_success)
               VALUES ('synthetic-fixtures','synthetic-v1','HEALTHY',now(),now())"""
        )
        connection.execute("INSERT INTO matching.job_ref(id) VALUES (%s)", (job,))
        connection.execute(
            """INSERT INTO matching.job_version
                 (id,job_id,version,jd_hash,rubric_hash,approved_by,approved_at,requirement_snapshot)
               VALUES (%s,%s,1,%s,%s,'synthetic-reviewer',now(),%s)""",
            (
                job_version,
                job,
                _digest(JOB_TEXT),
                _digest(rubric_json),
                Jsonb(json.loads(rubric_json)),
            ),
        )
        connection.execute(
            "UPDATE matching.job_ref SET active=true,current_job_version_id=%s WHERE id=%s",
            (job_version, job),
        )
        with connection.cursor() as cursor:
            cursor.executemany(
                """INSERT INTO matching.requirement
                    (id,job_version_id,kind,scoring_mode,points,source_quote)
                    VALUES (%s,%s,%s,%s,%s,%s)""",
                [
                    (
                        leaf.id,
                        job_version,
                        "MANDATORY"
                        if leaf.mandatory
                        else ("CONDITION" if leaf.category == "CONDITIONS" else "PREFERRED"),
                        leaf.mode,
                        leaf.points,
                        leaf.source_quote,
                    )
                    for leaf in approved.leaves()
                ],
            )
        connection.execute(
            "INSERT INTO matching.job_embedding VALUES (%s,%s,%s,%s)",
            (job_version, TEMPLATE, vectors.digest, Vector(vectors.query)),
        )
        connection.execute(
            """CREATE TEMP TABLE synthetic_seed ON COMMIT DROP AS
               SELECT i, gen_random_uuid() candidate, gen_random_uuid() profile,
                      gen_random_uuid() record, gen_random_uuid() grant_id
               FROM generate_series(1,%s) AS i""",
            (size,),
        )
        connection.execute(
            """INSERT INTO matching.candidate_ref(id,active,processing_allowed,processing_expires_at)
               SELECT candidate,true,true,now()+interval '1 day' FROM synthetic_seed"""
        )
        connection.execute(
            """INSERT INTO matching.source_record
                 (id,source,source_ref,subject_hmac,candidate_id,current_hash)
               SELECT record,'synthetic-fixtures','fixture-'||i,
                      encode(extensions.digest(i::text,'sha256'),'hex'),candidate,'fixture-content'
               FROM synthetic_seed"""
        )
        connection.execute(
            """INSERT INTO matching.processing_grant
                 (id,source_record_id,purpose,allowed_ops,legal_basis_ref,verified_by,
                  valid_from,valid_to,retention_until,version)
               SELECT grant_id,record,'talent_matching',
                      ARRAY['embed','search','evaluate','review'],
                      'synthetic','synthetic-reviewer',now()-interval '1 day',
                      now()+interval '1 day',now()+interval '2 days',1 FROM synthetic_seed"""
        )
        connection.execute(
            """INSERT INTO matching.profile_version
                 (id,candidate_id,content_hash,parser_version,preprocess_version,grant_fingerprint,quality)
               SELECT profile,candidate,'fixture-content','1',%s,'fixture-grant',
                      CASE WHEN i = 2 THEN 'BASIC' ELSE 'DETAIL' END
               FROM synthetic_seed""",
            (PREPROCESS,),
        )
        connection.execute(
            """INSERT INTO matching.profile_source
                 (profile_version_id,candidate_id,source_record_id,grant_id,source_content_hash)
               SELECT profile,candidate,record,grant_id,'fixture-content' FROM synthetic_seed"""
        )
        connection.execute(
            """UPDATE matching.candidate_ref c SET current_profile_version_id=s.profile
               FROM synthetic_seed s WHERE c.id=s.candidate"""
        )
        positive_section = evidence("fixture")
        connection.execute(
            """INSERT INTO matching.evidence
                 (profile_version_id,source_record_id,local_id,section_id,seq_no,kind,
                  canonical_text,raw_start,raw_end)
               SELECT profile,record,'e1','employment',1,'BULLET',
                      CASE WHEN i=1 THEN %s
                           WHEN i %% 2=0 THEN 'Studied Kubernetes in a training lab.'
                           ELSE 'Operated a Linux-based mechanical control console.' END,0,40
               FROM synthetic_seed""",
            (positive_section[0].text,),
        )
        connection.execute(
            """INSERT INTO matching.evidence
                 (profile_version_id,source_record_id,local_id,section_id,seq_no,kind,
                  canonical_text,raw_start,raw_end)
               SELECT profile,record,'e2','employment',2,'BULLET',%s,0,40
               FROM synthetic_seed WHERE i=1""",
            (positive_section[1].text,),
        )
        connection.execute(
            """INSERT INTO matching.embedding
                 (profile_version_id,chunk_id,model_digest,preprocess_version,embedding)
               SELECT profile,'e1',%s,%s,CASE WHEN i=1 THEN %s::extensions.vector
                   WHEN i %% 2=0 THEN %s::extensions.vector ELSE %s::extensions.vector END
               FROM synthetic_seed""",
            (
                vectors.digest,
                PREPROCESS,
                Vector(vectors.positive),
                Vector(vectors.near),
                Vector(vectors.far),
            ),
        )
        connection.execute(
            """INSERT INTO matching.embedding
                 (profile_version_id,chunk_id,model_digest,preprocess_version,embedding)
               SELECT profile,'dup-'||dup,%s,%s,%s
               FROM synthetic_seed CROSS JOIN generate_series(1,8) AS dup WHERE i=1""",
            (vectors.digest, PREPROCESS, Vector(vectors.positive)),
        )
        positive = connection.execute(
            "SELECT candidate,profile FROM synthetic_seed WHERE i=1"
        ).fetchone()
    return job_version, release, positive


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profiles", type=int, default=29_000)
    parser.add_argument("--repetitions", type=int, choices=range(1, 21), default=3)
    args = parser.parse_args()
    with synthetic_connection(os.environ["VC_TALENT_TEST_DSN"], autocommit=True) as connection:
        started = perf_counter()
        job, _, (candidate, profile) = seed(connection, args.profiles)
        seed_seconds = perf_counter() - started
        connection.execute("ANALYZE")
        timings = []
        for _ in range(args.repetitions):
            started = perf_counter()
            hits = forward(
                connection,
                query=QUERY,
                digest=DIGEST,
                preprocess=PREPROCESS,
                search=JOB_TEXT,
                approved_aliases={},
            )
            timings.append(round(perf_counter() - started, 3))
            assert hits[0].entity_id == candidate
            assert len(hits) == len({hit.entity_id for hit in hits})
        reverse_hits = reverse(
            connection,
            profile_id=profile,
            query=QUERY,
            digest=DIGEST,
            template=TEMPLATE,
            search="Kubernetes Linux",
            approved_aliases={},
        )
        assert reverse_hits[0].version_id == job
        with connection.transaction():
            connection.execute("SET LOCAL search_path = pg_catalog, extensions")
            register_vector(connection)
            plan = connection.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + VECTOR_CANDIDATES,
                {"query": Vector(QUERY), "digest": DIGEST, "preprocess": PREPROCESS, "limit": 200},
            ).fetchone()[0][0]
            keyword_plan = connection.execute(
                "EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) " + KEYWORD_EVIDENCE
            ).fetchone()[0][0]
    print(
        json.dumps(
            {
                "population": "synthetic fixture",
                "profiles": args.profiles,
                "planted_relevant_count": 1,
                "planted_hit_at_30": 1,
                "forward_seconds": timings,
                "seed_seconds": round(seed_seconds, 3),
                "vector_explain_execution_ms": plan["Execution Time"],
                "keyword_scan_explain_execution_ms": keyword_plan["Execution Time"],
                "candidate_deduplication": True,
                "reverse_top_job_hit": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
