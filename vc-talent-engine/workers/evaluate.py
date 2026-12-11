"""Evaluate a leased pair and commit only under the database's authority fence."""

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from contextlib import suppress
from json import dumps
from uuid import UUID

from adapters.ollama import InferenceError
from evaluation.evidence import (
    EvidenceSegment,
    InvalidProposal,
    ProposalBatch,
    assessment_from_proposals,
    serialize_input,
    validate_proposals,
)
from evaluation.rules import Mode, Rubric, VerifiedFact, assess_rule
from evaluation.score import evaluate
from retrieval.hybrid import tokens
from retrieval.select_segments import select_segments
from workers.queue import Completion, Queue

PromptMeasure = Callable[[str, dict], int]
Proposer = Callable[[str, dict, int], Awaitable[str]]
_CONTEXT_INPUT_LIMIT = 8192 - 512


async def evaluate_one(
    queue: Queue,
    propose: Proposer,
    measure_prompt: PromptMeasure,
    *,
    verified_facts: Callable[[UUID], Mapping[str, VerifiedFact]] | None = None,
) -> str:
    lease = await asyncio.to_thread(queue.claim)
    if lease is None:
        return "IDLE"

    async def heartbeat():
        while True:
            await asyncio.sleep(30)
            if not await asyncio.to_thread(queue.heartbeat, lease):
                return

    keepalive = asyncio.create_task(heartbeat())
    try:
        data = await asyncio.to_thread(queue.task_input, lease)
        if data is None:
            return await asyncio.to_thread(
                queue.fail,
                lease,
                error_code="AUTHORITY_LOST",
                retryable=False,
            )
        try:
            rubric = Rubric.model_validate_json(dumps(data["requirements"]))
        except (ValueError, KeyError, TypeError):
            return await asyncio.to_thread(
                queue.fail,
                lease,
                error_code="INVALID_RUBRIC",
                retryable=False,
            )
        segments = tuple(
            EvidenceSegment(
                row["local_id"],
                data["profile_id"],
                row["section_id"],
                row["seq_no"],
                row["canonical_text"],
                row["kind"],
            )
            for row in data["evidence"]
        )
        decisions = {}
        if rubric.evidence_leaves():
            schema = ProposalBatch.model_json_schema()
            try:
                selection = select_segments(
                    data["profile_id"],
                    segments,
                    {
                        leaf.id: frozenset(tokens(leaf.source_quote))
                        for leaf in rubric.evidence_leaves()
                    },
                    {},
                    lambda candidate: (
                        0
                        < measure_prompt(serialize_input(rubric, candidate), schema)
                        <= _CONTEXT_INPUT_LIMIT
                    ),
                )
                request = serialize_input(rubric, selection)
                input_tokens = measure_prompt(request, schema)
                async with asyncio.timeout(120):
                    for attempt in range(2):
                        raw = await propose(request, schema, input_tokens)
                        try:
                            decisions = assessment_from_proposals(
                                validate_proposals(raw, rubric, selection),
                                selection,
                            )
                            break
                        except InvalidProposal:
                            if attempt:
                                raise
            except (TimeoutError, InferenceError):
                return await asyncio.to_thread(
                    queue.fail,
                    lease,
                    error_code="MODEL_ERROR",
                    retryable=True,
                )
            except ValueError:
                return await asyncio.to_thread(
                    queue.fail,
                    lease,
                    error_code="MODEL_SCHEMA_INVALID",
                    retryable=False,
                )
        facts = (
            await asyncio.to_thread(verified_facts, lease.profile_version_id)
            if verified_facts is not None
            else {}
        )
        available_evidence = {segment.id for segment in segments}
        for leaf in rubric.leaves():
            if leaf.mode != Mode.RULE or leaf.predicate is None:
                continue
            fact = facts.get(leaf.predicate.fact)
            if fact is not None and not set(fact.evidence_ids) <= available_evidence:
                return await asyncio.to_thread(
                    queue.fail,
                    lease,
                    error_code="INVALID_RUBRIC",
                    retryable=False,
                )
            decisions[leaf.id] = assess_rule(leaf.predicate, fact)
        score = evaluate(rubric, decisions)
        details = {
            "requirements": [
                {
                    "id": ident,
                    "evidence_ids": assessment.evidence_ids,
                    "proposed_state": assessment.proposed_state or assessment.state,
                    "reason": assessment.reason or "VERIFIED_RULE",
                }
                for ident, assessment in decisions.items()
            ],
            "unknown_items": score.unknown_items,
            "unknown_mandatory": score.unknown_mandatory,
            "evidence_coverage": score.evidence_coverage,
        }
        assert score.score_min is not None and score.score_max is not None
        assert score.condition_min is not None and score.condition_max is not None
        return await asyncio.to_thread(
            queue.complete,
            lease,
            Completion(
                score.score_min,
                score.score_max,
                score.condition_min,
                score.condition_max,
                score.status,
                details,
            ),
        )
    finally:
        keepalive.cancel()
        with suppress(asyncio.CancelledError):
            await keepalive
