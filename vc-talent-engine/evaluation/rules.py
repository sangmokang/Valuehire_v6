"""Approved requirement trees and evaluation over verified facts."""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from enum import StrEnum
from math import isfinite
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


class State(StrEnum):
    MET = "MET"
    UNMET = "UNMET"
    UNKNOWN = "UNKNOWN"


class Mode(StrEnum):
    RULE = "RULE"
    EVIDENCE = "EVIDENCE"
    HUMAN = "HUMAN"


class Category(StrEnum):
    MANDATORY = "MANDATORY"
    PREFERRED = "PREFERRED"
    EDUCATION = "EDUCATION"
    CAREER = "CAREER"
    CONDITIONS = "CONDITIONS"


CATEGORY_POINTS = {
    Category.MANDATORY: 36,
    Category.PREFERRED: 14,
    Category.EDUCATION: 20,
    Category.CAREER: 20,
    Category.CONDITIONS: 10,
}

Identifier = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}$")]
Quote = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Points = Annotated[int, Field(ge=0, le=100)]


class ApprovedModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True, hide_input_in_errors=True)


class Equals(ApprovedModel):
    op: Literal["EQUALS"]
    fact: Identifier
    value: Annotated[str, StringConstraints(min_length=1, max_length=250)] | bool


class Minimum(ApprovedModel):
    op: Literal["MINIMUM"]
    fact: Identifier
    threshold: Annotated[float, Field(ge=0, allow_inf_nan=False)]


Predicate = Annotated[Equals | Minimum, Field(discriminator="op")]


class Requirement(ApprovedModel):
    id: Identifier
    source_quote: Quote
    op: Literal["LEAF", "AND", "OR"] = "LEAF"
    children: tuple[Requirement, ...] = Field(default=(), max_length=24)
    mandatory: bool = False
    essential_condition: bool = False
    mode: Mode | None = None
    predicate: Predicate | None = None
    category: Category | None = None
    points: Points = 0
    partial_credit: tuple[Points, ...] = Field(default=(), max_length=12)

    @model_validator(mode="after")
    def check_node(self) -> Requirement:
        if self.op == "LEAF":
            if self.children or self.mode is None:
                raise ValueError("a leaf requires a mode and cannot have children")
            if (self.mode == Mode.RULE) != (self.predicate is not None):
                raise ValueError("a predicate is required for RULE leaves only")
        elif not self.children or self.mode is not None or self.predicate is not None:
            raise ValueError("a group requires children and has no leaf mode or predicate")
        if bool(self.points) != (self.category is not None):
            raise ValueError("scored nodes require positive points and a category")
        if self.essential_condition and self.category != Category.CONDITIONS:
            raise ValueError("essential conditions must be scored in CONDITIONS")
        if self.partial_credit and (
            self.op != "LEAF"
            or len(set(self.partial_credit)) != len(self.partial_credit)
            or any(not 0 < award < self.points for award in self.partial_credit)
        ):
            raise ValueError("invalid approved partial credit values")
        return self


class Rubric(ApprovedModel):
    roots: tuple[Requirement, ...] = Field(min_length=1, max_length=24)
    threshold: Annotated[int, Field(ge=0, le=90)]

    @model_validator(mode="after")
    def check_tree(self) -> Rubric:
        points: Counter[Category] = Counter()
        seen: set[str] = set()

        def visit(node: Requirement, scored_ancestor: bool, mandatory_ancestor: bool) -> None:
            if node.id in seen or len(seen) == 100:
                raise ValueError("requirement IDs must be unique and within the node limit")
            seen.add(node.id)
            if scored_ancestor and node.points:
                raise ValueError("nested scoring would count the same requirement twice")
            if mandatory_ancestor and node.mandatory:
                raise ValueError("a mandatory group already controls its descendants")
            if node.category is not None:
                points[node.category] += node.points
            any_scored_branch = False
            for child in node.children:
                before = points.total()
                visit(
                    child,
                    scored_ancestor or bool(node.points),
                    mandatory_ancestor or node.mandatory,
                )
                if node.op == "OR" and points.total() > before:
                    if any_scored_branch:
                        raise ValueError("score an OR group instead of multiple alternatives")
                    any_scored_branch = True
                if node.op == "OR" and any(item.mandatory for item in _walk((child,))):
                    raise ValueError(
                        "an alternative cannot independently trigger mandatory failure"
                    )

        for root in self.roots:
            visit(root, False, False)
        if dict(points) != CATEGORY_POINTS:
            raise ValueError("category totals must match the approved ValueConnect rubric")
        if not any(node.mandatory for node in _walk(self.roots)):
            raise ValueError("at least one approved mandatory node is required")
        return self

    def leaves(self) -> tuple[Requirement, ...]:
        return tuple(node for node in _walk(self.roots) if node.op == "LEAF")

    def evidence_leaves(self) -> tuple[Requirement, ...]:
        return tuple(node for node in self.leaves() if node.mode == Mode.EVIDENCE)

    def validate_source(self, jd_text: str) -> None:
        if any(node.source_quote not in jd_text for node in _walk(self.roots)):
            raise ValueError("requirement quote must be present in the approved JD")


def _walk(nodes: tuple[Requirement, ...]) -> Iterator[Requirement]:
    for node in nodes:
        yield node
        yield from _walk(node.children)


@dataclass(frozen=True)
class Assessment:
    state: State
    reason: str | None = None
    evidence_ids: tuple[str, ...] = ()
    proposed_state: State | None = None
    needs_review: bool = False
    award: int | None = None


@dataclass(frozen=True)
class VerifiedFact:
    """An upstream verified and properly scoped fact with supporting local IDs."""

    value: str | bool | None = None
    lower: float | None = None
    upper: float | None = None
    evidence_ids: tuple[str, ...] = ()
    conflict: bool = False

    def __post_init__(self) -> None:
        for value in (self.lower, self.upper):
            if value is not None and (
                type(value) not in (int, float) or not isfinite(value) or value < 0
            ):
                raise ValueError("invalid verified bounds")
        if self.lower is not None and self.upper is not None and self.lower > self.upper:
            raise ValueError("reversed verified bounds")


def combine(op: Literal["AND", "OR"], states: tuple[State, ...]) -> State:
    if not states or op not in ("AND", "OR"):
        raise ValueError("expected a nonempty AND or OR group")
    dominant, neutral = (State.UNMET, State.MET) if op == "AND" else (State.MET, State.UNMET)
    if dominant in states:
        return dominant
    if all(state == neutral for state in states):
        return neutral
    return State.UNKNOWN


def assess_rule(predicate: Predicate, fact: VerifiedFact | None) -> Assessment:
    if fact is None or not fact.evidence_ids:
        return Assessment(State.UNKNOWN, "MISSING")
    if fact.conflict:
        return Assessment(State.UNKNOWN, "CONFLICT", fact.evidence_ids, needs_review=True)
    if isinstance(predicate, Equals):
        if type(fact.value) is not type(predicate.value):
            return Assessment(State.UNKNOWN, "UNSUPPORTED", fact.evidence_ids)
        result = State.MET if fact.value == predicate.value else State.UNMET
        return Assessment(result, evidence_ids=fact.evidence_ids)
    if fact.lower is not None and fact.lower >= predicate.threshold:
        return Assessment(State.MET, evidence_ids=fact.evidence_ids)
    if fact.upper is not None and fact.upper < predicate.threshold:
        return Assessment(State.UNMET, evidence_ids=fact.evidence_ids)
    return Assessment(State.UNKNOWN, "DATE_AMBIGUOUS", fact.evidence_ids)
