from datetime import UTC, date, datetime
from uuid import UUID

import pytest

from adapters.ollama import Model, Ollama
from evaluation.evidence import EvidenceSegment
from retrieval.hybrid import fuse, keyword_rank, partition_for_evaluation
from retrieval.identity import evaluation_date
from retrieval.select_segments import select_segments


def uid(value):
    return UUID(int=value)


def test_candidate_dedupe_before_keyword_limit():
    rows = [(uid(1), uid(4), "Kubernetes") for _ in range(8)]
    rows += [(uid(2), uid(5), "Kubernetes Linux"), (uid(3), uid(6), "Linux")]
    assert keyword_rank(rows, {"kubernetes", "linux"}, 2) == [
        (uid(2), uid(5)),
        (uid(1), uid(4)),
    ]


def test_rrf_and_audit_reproducible():
    vector = [(uid(1), uid(4)), (uid(2), uid(5)), (uid(3), uid(6))]
    keyword = [(uid(2), uid(5)), (uid(3), uid(6))]
    hits = fuse(vector, keyword)
    assert [hit.entity_id for hit in hits] == [uid(2), uid(3), uid(1)]
    primary, audit = partition_for_evaluation(hits, primary=1, audit=2, seed=23)
    assert primary == hits[:1]
    assert set(audit) == set(hits[1:])


def test_evaluation_date_tracks_seoul_midnight():
    assert evaluation_date(datetime(2026, 12, 11, 15, tzinfo=UTC)) == date(2026, 12, 12)
    with pytest.raises(ValueError, match="TIMEZONE_REQUIRED"):
        evaluation_date(datetime(2026, 12, 11, 15, tzinfo=UTC).replace(tzinfo=None))


def test_selector_preserves_header_and_adjacent_context_or_marks_incomplete():
    segments = (
        EvidenceSegment("e1", "v", "s", 1, "Employment header"),
        EvidenceSegment("e2", "v", "s", 2, "Kubernetes"),
        EvidenceSegment("e3", "v", "s", 3, "Was planned, no experience"),
    )
    args = ("v", segments, {"r1": frozenset({"kubernetes"})}, {})
    full = select_segments(*args, lambda selection: len(selection.provided_ids) <= 3)
    assert full.provided_ids == {"e1", "e2", "e3"}
    assert not full.incomplete_ids
    partial = select_segments(*args, lambda selection: len(selection.provided_ids) <= 2)
    assert not partial.provided_ids
    assert partial.incomplete_ids == {"r1"}


@pytest.mark.parametrize(
    "host",
    [
        "https://api.example.invalid:11434",
        "http://localhost:11434",
        "http://fixture@127.0.0.1:11434",
        "http://127.0.0.1:11434/redirect",
        "http://127.0.0.1:11434?url=cloud",
    ],
)
def test_inference_requires_literal_loopback_without_redirect_paths(host):
    with pytest.raises(ValueError, match="LOOPBACK_REQUIRED"):
        Ollama(host, "1", Model("qwen3:8b", "f" * 64), Model("qwen3-embedding:0.6b", "f" * 64))
