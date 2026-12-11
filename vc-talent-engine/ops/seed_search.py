"""Seed a fresh synthetic DB with local-Qwen embeddings for search service verification."""

import argparse
import asyncio
import json
import os
from pathlib import Path

from adapters.db import synthetic_connection
from adapters.ollama import Model, Ollama
from benchmark.database import DemoVectors, seed
from benchmark.fixtures import JOB_TEXT, PROFILE_TEXT


async def run(dsn: str, size: int, url: str) -> dict:
    manifest = json.loads(Path("config/release_manifest.json").read_text())
    ollama = Ollama(
        url,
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
    vectors = DemoVectors(query, *documents, ollama.embedding_model.digest)
    with synthetic_connection(dsn, autocommit=True) as connection:
        job, release, (candidate, profile) = seed(
            connection,
            size,
            vectors=vectors,
            manifest={"stage": "synthetic-web-search", "embedding": vectors.digest},
        )
        connection.execute("ANALYZE")
    return {
        "profiles": size,
        "model_digest": vectors.digest,
        "planted_candidate": str(candidate),
        "planted_profile": str(profile),
        "job_version": str(job),
        "release": str(release),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profiles", type=int, default=30)
    parser.add_argument(
        "--ollama-url",
        default=os.environ.get("VC_TALENT_OLLAMA_URL", "http://127.0.0.1:11435"),
    )
    args = parser.parse_args()
    report = asyncio.run(run(os.environ["VC_TALENT_TEST_DSN"], args.profiles, args.ollama_url))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
