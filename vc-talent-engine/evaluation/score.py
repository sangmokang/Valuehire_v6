"""Score approved rubric nodes and route results for human review."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from evaluation.rules import Assessment, Category, Requirement, Rubric, State, combine


class Status(StrEnum):
    REVIEW_READY = "REVIEW_READY"
    HOLD = "HOLD"
    KO_PROPOSED = "KO_PROPOSED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    TECH_ERROR = "TECH_ERROR"
    BELOW_REVIEW_THRESHOLD = "BELOW_REVIEW_THRESHOLD"


@dataclass(frozen=True)
class Score:
    status: Status
    score_min: int | None
    score_max: int | None
    condition_min: int | None
    condition_max: int | None
    unknown_mandatory: int
    unknown_items: tuple[str, ...]
    evidence_coverage: tuple[int, int]


def evaluate(
    rubric: Rubric,
    decisions: Mapping[str, Assessment],
    *,
    technical_error: bool = False,
    source_review: bool = False,
) -> Score:
    leaves = rubric.leaves()
    if technical_error:
        return Score(Status.TECH_ERROR, None, None, None, None, 0, (), (0, len(leaves)))
    leaf_ids = {node.id for node in leaves}
    if decisions.keys() - leaf_ids:
        raise ValueError("assessments must refer to approved leaves")

    capability = (0, 0)
    conditions = (0, 0)
    mandatory: list[State] = []
    essential: list[State] = []
    unknown: list[str] = []

    def visit(node: Requirement) -> State:
        nonlocal capability, conditions
        if node.op == "LEAF":
            assessment = decisions.get(node.id, Assessment(State.UNKNOWN, "MISSING"))
            state = assessment.state
            if state != State.UNKNOWN and not assessment.evidence_ids:
                raise ValueError("a confirmed state requires supporting evidence")
            if assessment.award is not None and (
                state != State.MET or assessment.award not in node.partial_credit
            ):
                raise ValueError("partial credit must be explicitly approved with MET")
            points = node.points if assessment.award is None else assessment.award
        else:
            state = combine(node.op, tuple(visit(child) for child in node.children))
            points = node.points
        if node.mandatory:
            mandatory.append(state)
        if node.essential_condition:
            essential.append(state)
        if state == State.UNKNOWN:
            unknown.append(node.id)
        low = points if state == State.MET else 0
        high = points if state != State.UNMET else 0
        if node.category == Category.CONDITIONS:
            conditions = (conditions[0] + low, conditions[1] + high)
        elif node.category is not None:
            capability = (capability[0] + low, capability[1] + high)
        return state

    for root in rubric.roots:
        visit(root)

    if source_review or any(decision.needs_review for decision in decisions.values()):
        status = Status.REVIEW_REQUIRED
    elif State.UNMET in mandatory:
        status = Status.KO_PROPOSED
    elif State.UNKNOWN in mandatory or any(state != State.MET for state in essential):
        status = Status.HOLD
    elif capability[1] < rubric.threshold:
        status = Status.BELOW_REVIEW_THRESHOLD
    elif capability[0] < rubric.threshold:
        status = Status.HOLD
    else:
        status = Status.REVIEW_READY
    return Score(
        status,
        *capability,
        *conditions,
        mandatory.count(State.UNKNOWN),
        tuple(unknown),
        (sum(bool(decision.evidence_ids) for decision in decisions.values()), len(leaves)),
    )


def adjusted_range(score: Score, adjustment: int, *, reason: str) -> tuple[int, int]:
    if type(adjustment) is not int or not -5 <= adjustment <= 5 or not reason.strip():
        raise ValueError("human correction requires a rationale and an adjustment within ±5")
    if None in (score.score_min, score.score_max, score.condition_min, score.condition_max):
        raise ValueError("technical errors cannot be scored")
    assert score.score_min is not None and score.score_max is not None
    assert score.condition_min is not None and score.condition_max is not None
    return (
        max(0, min(100, score.score_min + score.condition_min + adjustment)),
        max(0, min(100, score.score_max + score.condition_max + adjustment)),
    )
