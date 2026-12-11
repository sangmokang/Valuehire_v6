"""Exact candidate-level retrieval with deterministic rank fusion."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction
from uuid import UUID

from pgvector import Vector
from pgvector.psycopg import register_vector

VECTOR_CANDIDATES = """
WITH candidate_best AS (
    SELECT p.candidate_id, p.id AS profile_id,
           min(e.embedding OPERATOR(extensions.<=>) %(query)s) AS distance
    FROM matching.profile_version p
    JOIN matching.embedding e ON e.profile_version_id = p.id
    WHERE e.model_digest = %(digest)s
      AND e.preprocess_version = %(preprocess)s
      AND matching.eligible_profile(p.id, 'search')
    GROUP BY p.candidate_id, p.id
)
SELECT candidate_id, profile_id
FROM candidate_best
ORDER BY distance, candidate_id
LIMIT %(limit)s
"""

KEYWORD_EVIDENCE = """
SELECT p.candidate_id, p.id, e.canonical_text
FROM matching.profile_version p
JOIN matching.evidence e ON e.profile_version_id = p.id
WHERE matching.eligible_profile(p.id, 'search')
ORDER BY p.candidate_id
"""

TOKEN_PATTERN = re.compile(r"[^\W_][\w+#.\-]*", re.UNICODE)


def tokens(value: str) -> set[str]:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return {token.strip(".-") for token in TOKEN_PATTERN.findall(normalized)}


@dataclass(frozen=True)
class Rank:
    entity_id: UUID
    version_id: UUID
    vector_rank: int | None
    keyword_rank: int | None

    @property
    def score(self) -> Fraction:
        return sum(
            (Fraction(1, 60 + rank) for rank in (self.vector_rank, self.keyword_rank) if rank),
            start=Fraction(0),
        )


def fuse(vector: list[tuple[UUID, UUID]], keyword: list[tuple[UUID, UUID]]) -> list[Rank]:
    def index(rows):
        indexed = {}
        for entity, version in rows:
            if entity not in indexed:
                indexed[entity] = (version, len(indexed) + 1)
            elif indexed[entity][0] != version:
                raise ValueError("MIXED_RETRIEVAL_VERSIONS")
        return indexed

    vector_index, keyword_index = index(vector), index(keyword)
    fused = []
    for entity in vector_index.keys() | keyword_index.keys():
        vector_item = vector_index.get(entity)
        keyword_item = keyword_index.get(entity)
        if vector_item and keyword_item and vector_item[0] != keyword_item[0]:
            raise ValueError("MIXED_RETRIEVAL_VERSIONS")
        version = vector_item[0] if vector_item else keyword_item[0]
        fused.append(
            Rank(
                entity,
                version,
                vector_item[1] if vector_item else None,
                keyword_item[1] if keyword_item else None,
            )
        )
    return sorted(fused, key=lambda hit: (-hit.score, hit.entity_id))


def keyword_rank(rows, terms: set[str], limit: int) -> list[tuple[UUID, UUID]]:
    # Count a query token once per candidate, even when several excerpts repeat it.
    matches = {}
    for entity, version, text in rows:
        matched = terms & tokens(text)
        if matched:
            matches.setdefault((entity, version), set()).update(matched)
    scores = Counter({identity: len(matched) for identity, matched in matches.items()})
    return sorted(scores, key=lambda identity: (-scores[identity], identity))[:limit]


def _query_vector(values):
    if (
        len(values) != 1024
        or any(not math.isfinite(v) or abs(v) > 3.4e38 for v in values)
        or not any(values)
    ):
        raise ValueError("INVALID_QUERY_VECTOR")
    return Vector(values)


def _terms(search: str, approved_aliases: dict[str, tuple[str, ...]]) -> set[str]:
    if not 1 <= len(search) <= 4096 or len(approved_aliases) > 256:
        raise ValueError("INVALID_KEYWORD_QUERY")
    terms = tokens(search)
    for term in terms.copy():
        for alias in approved_aliases.get(term, ()):
            expanded = tokens(alias)
            if len(expanded) != 1 or len(alias) > 80:
                raise ValueError("INVALID_ALIAS")
            terms.update(expanded)
    if len(terms) > 256:
        raise ValueError("KEYWORD_LIMIT")
    return terms


def forward(connection, *, query, digest, preprocess, search, approved_aliases, limit=200):
    """Take both lists from the same snapshot, then recheck live before enqueue."""
    if not 1 <= limit <= 200:
        raise ValueError("INVALID_RETRIEVAL_LIMIT")
    terms = _terms(search, approved_aliases)
    vector = _query_vector(query)
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        connection.execute("SET LOCAL search_path = pg_catalog, extensions")
        register_vector(connection)
        vector_results = connection.execute(
            VECTOR_CANDIDATES,
            {"query": vector, "digest": digest, "preprocess": preprocess, "limit": limit},
        ).fetchall()
        with connection.cursor(name="vc_keyword_scan") as cursor:
            cursor.execute(KEYWORD_EVIDENCE)
            keyword_results = keyword_rank(cursor, terms, limit)
    return fuse(vector_results, keyword_results)


def partition_for_evaluation(ranks: list[Rank], *, primary: int, audit: int, seed: int):
    """Record omissions separately from primary matches."""
    from random import Random

    if primary < 0 or audit < 0:
        raise ValueError("INVALID_EVALUATION_LIMITS")
    primary_matches = ranks[:primary]
    omitted = ranks[primary:]
    audit_matches = Random(seed).sample(omitted, min(audit, len(omitted)))
    return primary_matches, audit_matches


VECTOR_JOBS = """
SELECT v.job_id, v.id
FROM matching.job_version v
JOIN matching.job_embedding e ON e.job_version_id = v.id
WHERE e.model_digest = %(digest)s
  AND e.query_template_version = %(template)s
  AND matching.eligible_job(v.id)
  AND matching.eligible_profile(%(profile)s, 'search')
ORDER BY e.embedding OPERATOR(extensions.<=>) %(query)s, v.job_id
LIMIT %(limit)s
"""

KEYWORD_JOBS = """
SELECT v.job_id, v.id, r.source_quote
FROM matching.job_version v
JOIN matching.requirement r ON r.job_version_id = v.id
WHERE matching.eligible_job(v.id)
  AND matching.eligible_profile(%s, 'search')
"""


def reverse(
    connection, *, profile_id, query, digest, template, search, approved_aliases, limit=200
):
    if not 1 <= limit <= 200:
        raise ValueError("INVALID_RETRIEVAL_LIMIT")
    terms = _terms(search, approved_aliases)
    vector = _query_vector(query)
    with connection.transaction():
        connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        connection.execute("SET LOCAL search_path = pg_catalog, extensions")
        register_vector(connection)
        vector_results = connection.execute(
            VECTOR_JOBS,
            {
                "profile": profile_id,
                "query": vector,
                "digest": digest,
                "template": template,
                "limit": limit,
            },
        ).fetchall()
        keyword_rows = connection.execute(KEYWORD_JOBS, (profile_id,))
        keyword_results = keyword_rank(keyword_rows, terms, limit)
    return fuse(vector_results, keyword_results)
