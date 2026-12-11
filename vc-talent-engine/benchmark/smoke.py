"""Run digest-pinned Qwen inference over a tiny known synthetic fixture."""

import argparse
import asyncio
import json
from pathlib import Path
from time import perf_counter

from adapters.ollama import Model, Ollama
from benchmark.fixtures import JOB_TEXT, PROFILE_TEXT, evidence, rubric
from evaluation.evidence import (
    EvidenceSelection,
    ProposalBatch,
    serialize_input,
    validate_proposals,
)


async def smoke(manifest: dict, base_url: str, repetitions: int) -> dict:
    ollama = Ollama(
        base_url,
        manifest["ollama_version"],
        Model(**manifest["chat_model"]),
        Model(**manifest["embedding_model"]),
    )
    started = perf_counter()
    vectors, token_count = await ollama.embed([PROFILE_TEXT, "산업용 로봇 영업"])
    await ollama.embed([JOB_TEXT], query=True)
    embedding_seconds = perf_counter() - started
    approved_rubric = rubric()
    selection = EvidenceSelection("synthetic-v1", evidence("synthetic-v1"), frozenset({"e1", "e2"}))
    request = serialize_input(approved_rubric, selection)
    schema = ProposalBatch.model_json_schema()
    runs = []
    for _ in range(repetitions):
        started = perf_counter()
        # This fixed fixture is bounded independently from user data. The server
        # reports the rendered prompt token count for every validated response.
        raw, metrics = await ollama.propose(request, schema, input_tokens=7680)
        proposals = validate_proposals(raw, approved_rubric, selection)
        runs.append(
            {
                "wall_seconds": round(perf_counter() - started, 3),
                "metrics": metrics,
                "states": {ident: proposal.proposed_state for ident, proposal in proposals.items()},
                "expected_attribution": all(
                    proposals[requirement].proposed_state == "MET"
                    and expected_id in proposals[requirement].evidence_ids
                    for requirement, expected_id in (("r1", "e1"), ("r2", "e2"))
                ),
            }
        )
    return {
        "data_class": "synthetic",
        "embedding_dimensions": len(vectors[0]),
        "embedding_token_count": token_count,
        "embedding_seconds": round(embedding_seconds, 3),
        "models": [manifest["chat_model"], manifest["embedding_model"]],
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, default=Path("config/release_manifest.json"))
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11435")
    parser.add_argument("--repetitions", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    result = asyncio.run(
        smoke(
            json.loads(args.manifest.read_text()),
            args.ollama_url,
            args.repetitions,
        )
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    if not all(run["expected_attribution"] for run in result["runs"]):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
