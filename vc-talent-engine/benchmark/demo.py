"""Synthetic forward and reverse requests sharing one fenced evaluation."""

import argparse
import asyncio
import json
import os
import platform
import subprocess
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from uuid import UUID

from pgvector import Vector
from pgvector.psycopg import register_vector

from adapters.db import synthetic_connection
from adapters.ollama import SYSTEM, Model, Ollama
from benchmark.database import DIGEST, QUERY, TEMPLATE, DemoVectors, seed
from benchmark.fixtures import JOB_TEXT, PROFILE_TEXT, evidence
from ingestion.parser import RecordMapping
from ingestion.persist import PREPROCESS_VERSION, ingest_synthetic_document
from retrieval.hybrid import forward, reverse
from workers.dispatch import create_ranked_run
from workers.evaluate import evaluate_one
from workers.queue import Queue

SYNTHETIC_ACTOR = UUID("c39af384-0bd1-4447-ae05-b85c1aa34a8d")


def _fixture_prompt_budget(request: str, schema: dict) -> int:
    # This demo accepts no caller text. Bound its fixture independently and
    # reserve room for all chat rendering and generation, then check API tokens.
    envelope = len((request + SYSTEM + json.dumps(schema)).encode())
    if envelope > 4000:
        raise ValueError("FIXTURE_REQUEST_LIMIT")
    return 7680


async def _fixed_proposals(_request: str, _schema: dict, _input_tokens: int):
    return json.dumps(
        {
            "requirements": [
                {"id": "r1", "evidence_ids": ["e1"], "proposed_state": "MET"},
                {"id": "r2", "evidence_ids": ["e2"], "proposed_state": "MET"},
            ],
        }
    )


def _publish_synthetic_update(dsn, connection, profile, digest, vector):
    """Exercise the authorized parser and attach an embedding to its current version."""
    record, grant = connection.execute(
        "SELECT source_record_id, grant_id FROM matching.profile_source WHERE profile_version_id=%s",
        (profile,),
    ).fetchone()
    sections = [item.text for item in evidence("fixture")]
    document = json.dumps({"id": "fixture-1", "summary": "\n".join(sections)}).encode()
    with connection.transaction():
        connection.execute(
            "UPDATE matching.source_record SET current_hash=%s WHERE id=%s",
            (sha256(document).hexdigest(), record),
        )
        connection.execute(
            "UPDATE matching.processing_grant SET allowed_ops=allowed_ops || ARRAY['parse'] "
            "WHERE id=%s",
            (grant,),
        )
    with TemporaryDirectory() as directory:
        path = Path(directory) / "synthetic-profile.json"
        path.write_bytes(document)
        current_profile = ingest_synthetic_document(
            dsn,
            path,
            source_record_id=record,
            grant_id=grant,
            mapping=RecordMapping("id", "fixture-1", ("summary",)),
            detailed=True,
        )
    with connection.transaction():
        connection.execute("SET LOCAL search_path=pg_catalog,extensions")
        register_vector(connection)
        connection.execute(
            """INSERT INTO matching.embedding
                 (profile_version_id,chunk_id,model_digest,preprocess_version,embedding)
               SELECT %s,'e1',%s,%s,%s WHERE matching.eligible_profile(%s,'embed')""",
            (current_profile, digest, PREPROCESS_VERSION, Vector(vector), current_profile),
        )
    return current_profile


async def run_demo(dsn: str, manifest: dict | None, ollama_url: str) -> dict:
    started = perf_counter()
    vectors = None
    query = reverse_query = QUERY
    digest = DIGEST
    propose = _fixed_proposals
    if manifest is not None:
        ollama = Ollama(
            ollama_url,
            manifest["ollama_version"],
            Model(**manifest["chat_model"]),
            Model(**manifest["embedding_model"]),
        )
        (query,), _ = await ollama.embed([JOB_TEXT], query=True)
        documents, _ = await ollama.embed(
            [
                PROFILE_TEXT,
                "Studied Kubernetes in a training lab.",
                "Operated a Linux-based mechanical control console.",
            ]
        )
        reverse_query = documents[0]
        digest = ollama.embedding_model.digest
        vectors = DemoVectors(query, *documents, digest)

        async def local_proposals(request, schema, input_tokens):
            raw, _ = await ollama.propose(request, schema, input_tokens=input_tokens)
            return raw

        propose = local_proposals

    def open_as(role):
        connection = synthetic_connection(dsn)
        if role == "eval":
            connection.execute("SET ROLE matching_eval_worker")
        return connection

    queue = Queue(lambda: open_as("eval"))
    dispatcher = Queue(lambda: open_as("migrator"))
    with synthetic_connection(dsn, autocommit=True) as connection:
        job, release, (_, profile) = seed(connection, 2, vectors=vectors, manifest=manifest)
        connection.execute(
            """INSERT INTO matching.reviewer_assignment (reviewer_id,job_version_id)
               VALUES (%s,%s)""",
            (SYNTHETIC_ACTOR, job),
        )
        profile = _publish_synthetic_update(dsn, connection, profile, digest, reverse_query)
        ranked_candidates = forward(
            connection,
            query=query,
            digest=digest,
            preprocess=PREPROCESS_VERSION,
            search=JOB_TEXT,
            approved_aliases={},
        )
        ranked_jobs = reverse(
            connection,
            profile_id=profile,
            query=reverse_query,
            digest=digest,
            template=TEMPLATE,
            search=PROFILE_TEXT,
            approved_aliases={},
        )
        forward_run, _ = create_ranked_run(
            dispatcher,
            connection,
            ranked_candidates,
            direction="FORWARD",
            trigger="fixture-forward",
            release_id=release,
            input_version_id=job,
            now=datetime.now(UTC),
            seed=1,
        )
        reverse_run, _ = create_ranked_run(
            dispatcher,
            connection,
            ranked_jobs,
            direction="REVERSE",
            trigger="fixture-reverse",
            release_id=release,
            input_version_id=profile,
            now=datetime.now(UTC),
            seed=1,
        )
    transition = await evaluate_one(queue, propose, _fixture_prompt_budget)
    with synthetic_connection(dsn) as connection:
        results = connection.execute(
            """SELECT status, score_min, score_max, condition_min, condition_max
               FROM matching.live_results"""
        ).fetchall()
        states = connection.execute(
            "SELECT trigger,state FROM matching.job_run ORDER BY trigger"
        ).fetchall()
        task_counts = connection.execute("SELECT count(*) FROM matching.task").fetchone()[0]
    if states != [("FORWARD", "COMPLETE"), ("REVERSE", "COMPLETE")] or len(results) != 1:
        raise RuntimeError(f"DEMO_NOT_COMPLETE: {transition}")
    return {
        "model_mode": "local_qwen" if manifest else "fixed_synthetic_proposals",
        "tasks": task_counts,
        "results": len(results),
        "review_status": results[0][0],
        "capability_range": results[0][1:3],
        "condition_range": results[0][3:],
        "reviewer_id": str(SYNTHETIC_ACTOR),
        "run_ids": [str(forward_run), str(reverse_run)],
        "wall_seconds": round(perf_counter() - started, 3),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--ollama", action="store_true")
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11435")
    args = parser.parse_args()
    manifest = None
    if args.ollama:
        manifest = json.loads(Path("config/release_manifest.json").read_text())
        manifest["lock_sha256"] = sha256(Path("uv.lock").read_bytes()).hexdigest()
        manifest["git_base_commit"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            text=True,
        ).strip()
        manifest["operating_system"] = platform.platform()
    report = asyncio.run(run_demo(os.environ["VC_TALENT_TEST_DSN"], manifest, args.ollama_url))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
