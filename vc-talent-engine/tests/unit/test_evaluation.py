import itertools
import json

import pytest

from evaluation.evidence import (
    EvidenceSegment,
    EvidenceSelection,
    InvalidProposal,
    assessment_from_proposals,
    evidence_context,
    serialize_input,
    validate_proposals,
)
from evaluation.rules import (
    Assessment,
    Category,
    Minimum,
    Mode,
    Requirement,
    Rubric,
    State,
    VerifiedFact,
    assess_rule,
    combine,
)
from evaluation.score import Status, adjusted_range, evaluate


@pytest.fixture
def rubric():
    return Rubric(
        roots=(
            Requirement(
                id="must",
                op="OR",
                source_quote="Kafka or equivalent",
                mandatory=True,
                category=Category.MANDATORY,
                points=36,
                children=(
                    Requirement(id="kafka", source_quote="Kafka", mode=Mode.EVIDENCE),
                    Requirement(id="alt", source_quote="equivalent", mode=Mode.HUMAN),
                ),
            ),
            Requirement(
                id="preferred",
                source_quote="Preferred",
                mode=Mode.HUMAN,
                category=Category.PREFERRED,
                points=14,
            ),
            Requirement(
                id="qualification",
                source_quote="Education",
                mode=Mode.HUMAN,
                category=Category.EDUCATION,
                points=20,
            ),
            Requirement(
                id="career",
                source_quote="Career",
                mode=Mode.HUMAN,
                category=Category.CAREER,
                points=20,
            ),
            Requirement(
                id="condition",
                source_quote="Salary",
                mode=Mode.HUMAN,
                category=Category.CONDITIONS,
                points=10,
            ),
        ),
        threshold=36,
    )


def test_jd_approval_rejects_invalid_tree_and_quote(rubric):
    assert Rubric.model_validate_json(rubric.model_dump_json()) == rubric
    rubric.validate_source("Kafka or equivalent / Preferred / Education / Career / Salary")
    with pytest.raises(ValueError, match="quote"):
        rubric.validate_source("Kafka or equivalent")
    payload = rubric.model_dump(mode="json")
    payload["roots"][0]["children"][0]["mandatory"] = True
    with pytest.raises(ValueError, match="mandatory"):
        Rubric.model_validate_json(json.dumps(payload))

    payload = rubric.model_dump(mode="json")
    payload["roots"][0]["children"][0].update(category="MANDATORY", points=1)
    with pytest.raises(ValueError, match="nested scoring"):
        Rubric.model_validate_json(json.dumps(payload))

    payload = rubric.model_dump(mode="json")
    payload["roots"][0]["id"] = "preferred"
    with pytest.raises(ValueError, match="unique"):
        Rubric.model_validate_json(json.dumps(payload))

    payload = rubric.model_dump(mode="json")
    payload["roots"][1]["points"] = 13
    with pytest.raises(ValueError, match="category totals"):
        Rubric.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize(("left", "right"), tuple(itertools.product(State, repeat=2)))
def test_all_kleene_truth_table_combinations(left, right):
    order = (State.UNMET, State.UNKNOWN, State.MET)
    both = (left, right)
    assert combine("AND", both) == min(both, key=order.index)
    assert combine("OR", both) == max(both, key=order.index)


@pytest.mark.parametrize(
    ("lower", "upper", "expected"),
    [
        (3, 4, State.MET),
        (1, 2.999, State.UNMET),
        (1, 4, State.UNKNOWN),
        (1, None, State.UNKNOWN),
        (None, None, State.UNKNOWN),
    ],
)
def test_verified_duration_bounds(lower, upper, expected):
    rule = Minimum(op="MINIMUM", fact="kafka_years", threshold=3)
    assert (
        assess_rule(rule, VerifiedFact(lower=lower, upper=upper, evidence_ids=("e1",))).state
        == expected
    )
    assert assess_rule(rule, VerifiedFact(lower=5)).state == State.UNKNOWN


def test_scoring_ranges_status_and_verified_or(rubric):
    sparse = evaluate(rubric, {})
    assert sparse.status == Status.HOLD
    assert (sparse.score_min, sparse.score_max) == (0, 90)
    assert (sparse.condition_min, sparse.condition_max) == (0, 10)

    met = Assessment(State.MET, evidence_ids=("e1",))
    unmet = Assessment(State.UNMET, evidence_ids=("e2",))
    assert evaluate(rubric, {"kafka": unmet, "alt": met}).status == Status.REVIEW_READY
    assert evaluate(rubric, {"kafka": unmet}).status == Status.HOLD
    assert evaluate(rubric, {"kafka": unmet, "alt": unmet}).status == Status.KO_PROPOSED
    assert adjusted_range(sparse, 5, reason="Reviewed experience") == (5, 100)
    error = evaluate(rubric, {}, technical_error=True)
    assert error.status == Status.TECH_ERROR
    assert error.score_min is None


def test_partial_credit_must_match_approved_mapping(rubric):
    payload = rubric.model_dump(mode="json")
    payload["roots"][3]["partial_credit"] = [5, 10]
    rubric = Rubric.model_validate_json(json.dumps(payload))

    decisions = {"career": Assessment(State.MET, evidence_ids=("e1",), award=5)}
    score = evaluate(rubric, decisions)
    assert (score.score_min, score.score_max) == (5, 75)

    decisions["career"] = Assessment(State.MET, evidence_ids=("e1",), award=9)
    with pytest.raises(ValueError, match="approved"):
        evaluate(rubric, decisions)


@pytest.fixture
def selection():
    return EvidenceSelection(
        "pv1",
        (
            EvidenceSegment("e1", "pv1", "s1", 1, "Side projects", "HEADER"),
            EvidenceSegment("e2", "pv1", "s1", 2, "Kafka"),
            EvidenceSegment("e3", "pv1", "s1", 3, "운영 경험은 없었고 학습 중"),
            EvidenceSegment("e4", "pv1", "s2", 1, "Other projects"),
        ),
        frozenset({"e1", "e2", "e3"}),
    )


@pytest.mark.parametrize(
    "payload",
    [
        '{"requirements":[]}',
        '{"requirements":[{"id":"kafka","evidence_ids":["e4"],"proposed_state":"MET"}]}',
        '{"requirements":[{"id":"kafka","evidence_ids":["e2","e2"],"proposed_state":"MET"}]}',
        '{"requirements":[{"id":"kafka","evidence_ids":[],"proposed_state":"UNMET"}]}',
        '{"requirements":[{"id":"kafka","evidence_ids":[],"proposed_state":"MAYBE"}]}',
        '{"requirements":[{"id":"kafka","evidence_ids":["e2"],"proposed_state":"MET","score":99}]}',
        '{"requirements":[{"id":"alt","id":"kafka","evidence_ids":["e2"],"proposed_state":"MET"}]}',
        '{"requirements":[{"id":"kafka","evidence_ids":["e2"],"proposed_state":"MET"}',
        '{"requirements":[{"id":"kafka","evidence_ids":[1],"proposed_state":"MET"}]}',
    ],
)
def test_rejects_invalid_and_unprovided_model_citations(rubric, selection, payload):
    with pytest.raises(InvalidProposal):
        validate_proposals(payload, rubric, selection)


def test_rejects_cross_profile_even_if_local_ids_match(selection):
    with pytest.raises(ValueError, match="selection"):
        EvidenceSelection("other", selection.segments, selection.provided_ids)


def test_negation_context_and_truncation_are_unconfirmed(rubric, selection):
    payload = '{"requirements":[{"id":"kafka","evidence_ids":["e2"],"proposed_state":"MET"}]}'
    decisions = assessment_from_proposals(validate_proposals(payload, rubric, selection), selection)
    assert tuple(segment.id for segment in evidence_context("e2", selection)) == ("e1", "e2", "e3")
    assert decisions["kafka"].state == State.UNKNOWN
    assert decisions["kafka"].reason == "NEGATION_CONTEXT"
    assert decisions["kafka"].proposed_state == State.MET
    assert evaluate(rubric, decisions).status == Status.REVIEW_REQUIRED

    truncated = EvidenceSelection(
        selection.profile_version_id,
        selection.segments,
        selection.provided_ids,
        frozenset({"kafka"}),
    )
    provider_input = json.loads(serialize_input(rubric, truncated))
    assert provider_input["requirements"] == [
        {"id": "kafka", "source_quote": "Kafka", "selection_complete": False}
    ]
    assert "e4" not in {item["id"] for item in provider_input["evidence"]}
    decisions = assessment_from_proposals(validate_proposals(payload, rubric, truncated), truncated)
    assert decisions["kafka"].reason == "TRUNCATED"
    assert decisions["kafka"].state == State.UNKNOWN

    missing_context = EvidenceSelection(
        selection.profile_version_id, selection.segments, frozenset({"e2"})
    )
    decisions = assessment_from_proposals(
        validate_proposals(payload, rubric, missing_context), missing_context
    )
    assert decisions["kafka"].reason == "TRUNCATED"
