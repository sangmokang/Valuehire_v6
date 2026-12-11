"""Pure request validation and result mapping for the synthetic search API."""

from dataclasses import dataclass
from datetime import datetime

from retrieval.hybrid import Rank

POOL_LIMIT = 200
PAGE_SIZES = (25, 50, 100)
MAX_QUERY_CHARS = 4096


@dataclass(frozen=True)
class SearchRequest:
    query: str
    page_size: int
    offset: int


def parse_search_request(payload: object) -> SearchRequest:
    if not isinstance(payload, dict):
        raise ValueError("INVALID_BODY")  # noqa: TRY004 - every client error is a 422 contract code.
    query = payload.get("query")
    if not isinstance(query, str) or not 1 <= len(query) <= MAX_QUERY_CHARS:
        raise ValueError("INVALID_QUERY")
    page_size = payload.get("page_size", 50)
    if type(page_size) is not int or page_size not in PAGE_SIZES:
        raise ValueError("INVALID_PAGE_SIZE")
    offset = payload.get("offset", 0)
    if type(offset) is not int or offset < 0:
        raise ValueError("INVALID_OFFSET")
    if offset + page_size > POOL_LIMIT:
        raise ValueError("OFFSET_BEYOND_POOL")
    return SearchRequest(query, page_size, offset)


def result_payload(
    ranks: list[Rank],
    *,
    request: SearchRequest,
    digest: str,
    preprocess: str,
    retrieved_at: datetime,
) -> dict:
    window = ranks[request.offset : request.offset + request.page_size]
    return {
        "status": "ok",
        "query": request.query,
        "page": {"size": request.page_size, "offset": request.offset, "pool_limit": POOL_LIMIT},
        "total_matched": len(ranks),
        "items": [
            {
                "candidate_id": str(rank.entity_id),
                "profile_version_id": str(rank.version_id),
                "score": float(rank.score),
                "vector_rank": rank.vector_rank,
                "keyword_rank": rank.keyword_rank,
            }
            for rank in window
        ],
        "engine": {
            "model_digest": digest,
            "preprocess_version": preprocess,
            "retrieval": "exact-hybrid-v1",
        },
        "retrieved_at": retrieved_at.isoformat(),
    }
