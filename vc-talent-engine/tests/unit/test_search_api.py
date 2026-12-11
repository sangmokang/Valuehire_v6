"""Search API contract and HTTP wiring without a database."""

from contextlib import contextmanager
from datetime import UTC, datetime
from fractions import Fraction
from uuid import UUID

import httpx
import psycopg
import pytest

from adapters.ollama import InferenceError
from retrieval.hybrid import Rank
from search_service.api import create_app
from search_service.contract import PAGE_SIZES, POOL_LIMIT, parse_search_request, result_payload

ORIGIN = "http://127.0.0.1:8752"
DIGEST = "a" * 64
PREPROCESS = "synthetic-text-v1"
NOW = datetime(2026, 12, 12, 0, 0, tzinfo=UTC)


def uid(value):
    return UUID(int=value)


def ranks(count):
    return [Rank(uid(i + 1), uid(100 + i + 1), i + 1, None) for i in range(count)]


def test_request_defaults_and_page_sizes():
    request = parse_search_request({"query": "Kubernetes"})
    assert (request.query, request.page_size, request.offset) == ("Kubernetes", 50, 0)
    for size in PAGE_SIZES:
        assert parse_search_request({"query": "q", "page_size": size}).page_size == size


def test_query_is_literal_and_echoed_verbatim():
    query = "%_'\"Kubernetes\nBackend  "
    request = parse_search_request({"query": query})
    assert request.query == query
    payload = result_payload(
        ranks(1), request=request, digest=DIGEST, preprocess=PREPROCESS, retrieved_at=NOW
    )
    assert payload["query"] == query


@pytest.mark.parametrize(
    ("payload", "code"),
    [
        (None, "INVALID_BODY"),
        ([], "INVALID_BODY"),
        ({}, "INVALID_QUERY"),
        ({"query": ""}, "INVALID_QUERY"),
        ({"query": "x" * 4097}, "INVALID_QUERY"),
        ({"query": 5}, "INVALID_QUERY"),
        ({"query": "q", "page_size": 30}, "INVALID_PAGE_SIZE"),
        ({"query": "q", "page_size": "50"}, "INVALID_PAGE_SIZE"),
        ({"query": "q", "page_size": True}, "INVALID_PAGE_SIZE"),
        ({"query": "q", "offset": -1}, "INVALID_OFFSET"),
        ({"query": "q", "offset": 0.5}, "INVALID_OFFSET"),
        ({"query": "q", "offset": True}, "INVALID_OFFSET"),
        ({"query": "q", "offset": 151}, "OFFSET_BEYOND_POOL"),
    ],
)
def test_invalid_requests_fail_with_codes(payload, code):
    with pytest.raises(ValueError, match=code):
        parse_search_request(payload)


def test_offset_pool_boundary():
    assert parse_search_request({"query": "q", "offset": POOL_LIMIT - 50}).offset == 150
    with pytest.raises(ValueError, match="OFFSET_BEYOND_POOL"):
        parse_search_request({"query": "q", "page_size": 100, "offset": 101})


def test_payload_windows_and_recomputable_score():
    request = parse_search_request({"query": "q", "page_size": 25, "offset": 1})
    payload = result_payload(
        ranks(3), request=request, digest=DIGEST, preprocess=PREPROCESS, retrieved_at=NOW
    )
    assert payload["total_matched"] == 3
    assert payload["page"] == {"size": 25, "offset": 1, "pool_limit": POOL_LIMIT}
    assert [item["candidate_id"] for item in payload["items"]] == [str(uid(2)), str(uid(3))]
    first = payload["items"][0]
    assert first["profile_version_id"] == str(uid(102))
    assert first["vector_rank"] == 2 and first["keyword_rank"] is None
    assert first["score"] == float(Fraction(1, 62))
    assert payload["engine"]["model_digest"] == DIGEST
    assert payload["engine"]["preprocess_version"] == PREPROCESS
    assert payload["retrieved_at"] == NOW.isoformat()


def test_payload_empty_results():
    request = parse_search_request({"query": "q"})
    payload = result_payload(
        [], request=request, digest=DIGEST, preprocess=PREPROCESS, retrieved_at=NOW
    )
    assert payload["items"] == [] and payload["total_matched"] == 0


class FakeConnection:
    def execute(self, _sql):
        return self

    def fetchone(self):
        return (1,)


@pytest.fixture
def wired(monkeypatch):
    captured = {}

    def fake_forward(connection, *, query, digest, preprocess, search, approved_aliases, limit=200):
        captured.update(
            query=query, digest=digest, preprocess=preprocess, search=search, limit=limit
        )
        return ranks(3)

    monkeypatch.setattr("search_service.api.forward", fake_forward)

    @contextmanager
    def connect():
        yield FakeConnection()

    async def embed(query):
        captured["embedded"] = query
        return [1.0] + [0.0] * 1023

    app = create_app(connect, embed, origin=ORIGIN, digest=DIGEST, preprocess=PREPROCESS)
    return app, captured


def client(app, address="127.0.0.1"):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(address, 8000)), base_url=ORIGIN
    )


@pytest.mark.asyncio
async def test_health_and_search_contract(wired):
    app, captured = wired
    async with client(app) as http:
        health = await http.get("/health")
        assert health.status_code == 200
        assert health.json()["status"] == "ok" and health.json()["db"] == "up"
        assert health.headers["Cache-Control"] == "no-store"
        assert health.headers["X-Content-Type-Options"] == "nosniff"

        response = await http.post("/api/search", json={"query": "Kubernetes", "page_size": 25})
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["total_matched"] == 3 and len(body["items"]) == 3
        assert captured["search"] == "Kubernetes"
        assert captured["embedded"] == "Kubernetes"
        assert captured["digest"] == DIGEST and captured["preprocess"] == PREPROCESS


@pytest.mark.asyncio
async def test_loopback_and_host_required(wired):
    app, _ = wired
    async with client(app, address="10.0.0.1") as http:
        assert (await http.get("/health")).status_code == 403
        assert (await http.post("/api/search", json={"query": "q"})).status_code == 403
    async with client(app) as http:
        assert (await http.get("/health", headers={"Host": "evil.invalid"})).status_code == 403


@pytest.mark.asyncio
async def test_invalid_body_and_content_type(wired):
    app, _ = wired
    async with client(app) as http:
        assert (await http.post("/api/search", json={})).status_code == 422
        assert (await http.post("/api/search", json={"query": "q", "offset": -1})).json() == {
            "detail": "INVALID_OFFSET"
        }
        text = await http.post(
            "/api/search", content="query=q", headers={"Content-Type": "text/plain"}
        )
        assert text.status_code == 415
        broken = await http.post(
            "/api/search", content="{", headers={"Content-Type": "application/json"}
        )
        assert broken.status_code == 422 and broken.json() == {"detail": "INVALID_BODY"}


@pytest.mark.asyncio
async def test_inference_and_database_failures_are_503(monkeypatch):
    @contextmanager
    def connect():
        yield FakeConnection()

    async def failing_embed(_query):
        raise InferenceError("LOCAL_INFERENCE_FAILED")

    app = create_app(connect, failing_embed, origin=ORIGIN, digest=DIGEST, preprocess=PREPROCESS)
    async with client(app) as http:
        response = await http.post("/api/search", json={"query": "q"})
        assert response.status_code == 503
        assert response.json() == {"detail": "LOCAL_INFERENCE_FAILED"}

    @contextmanager
    def broken_connect():
        raise psycopg.OperationalError("connection failed")
        yield  # pragma: no cover

    async def embed(_query):
        return [1.0] + [0.0] * 1023

    app = create_app(broken_connect, embed, origin=ORIGIN, digest=DIGEST, preprocess=PREPROCESS)
    async with client(app) as http:
        assert (await http.get("/health")).status_code == 503
        assert (await http.post("/api/search", json={"query": "q"})).status_code == 503
