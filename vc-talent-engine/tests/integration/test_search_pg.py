"""Search API against a real dedicated synthetic PostgreSQL database."""

from __future__ import annotations

import os
from contextlib import contextmanager

import httpx
import psycopg
import pytest

from adapters.db import synthetic_connection
from benchmark.database import DIGEST, PREPROCESS, QUERY, seed
from benchmark.fixtures import JOB_TEXT
from search_service.api import create_app

ORIGIN = "http://127.0.0.1:8752"


@pytest.fixture
def database():
    dsn = os.getenv("VC_TALENT_SEARCH_TEST_DSN")
    if not dsn:
        pytest.skip("requires the separately migrated vc_talent_synthetic_search_test database")
    from psycopg.conninfo import conninfo_to_dict

    settings = conninfo_to_dict(dsn)
    assert settings.get("dbname") == "vc_talent_synthetic_search_test", "use the isolated test DB"
    host = settings.get("host", "")
    assert host.startswith("/"), "use the local staging Unix socket"
    with psycopg.connect(dsn, autocommit=True) as conn:
        tables = [
            row[0]
            for row in conn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname='matching' ORDER BY tablename"
            )
        ]
        conn.execute("TRUNCATE " + ", ".join(f"matching.{name}" for name in tables) + " CASCADE")
        conn.execute("INSERT INTO matching.engine_state DEFAULT VALUES")
    with synthetic_connection(dsn, autocommit=True) as conn:
        job, _release, (candidate, profile) = seed(conn, 4)
    return dsn, candidate, profile, job


@pytest.fixture
def app(database):
    dsn, candidate, profile, job = database

    @contextmanager
    def connect():
        with synthetic_connection(dsn) as conn:
            yield conn

    async def embed(_query):
        return QUERY

    application = create_app(connect, embed, origin=ORIGIN, digest=DIGEST, preprocess=PREPROCESS)
    return application, candidate, profile, job


def client(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=("127.0.0.1", 8000)), base_url=ORIGIN
    )


@pytest.mark.asyncio
async def test_search_ranks_planted_candidate_first(app):
    application, candidate, _profile, _job = app
    async with client(application) as http:
        health = await http.get("/health")
        assert health.status_code == 200 and health.json()["db"] == "up"
        response = await http.post("/api/search", json={"query": JOB_TEXT, "page_size": 25})
        assert response.status_code == 200
        body = response.json()
        assert body["total_matched"] >= 1
        assert body["items"][0]["candidate_id"] == str(candidate)
        assert body["engine"]["model_digest"] == DIGEST
        assert body["engine"]["preprocess_version"] == PREPROCESS
        scores = [item["score"] for item in body["items"]]
        assert scores == sorted(scores, reverse=True)


@pytest.mark.asyncio
async def test_keyword_search_matches_evidence_tokens(app):
    application, candidate, _profile, _job = app
    async with client(application) as http:
        # "training" appears only in the even-fixture evidence, never in the planted profile.
        response = await http.post("/api/search", json={"query": "training"})
        assert response.status_code == 200
        body = response.json()
        hits = {item["candidate_id"]: item for item in body["items"]}
        assert hits[str(candidate)]["keyword_rank"] is None
        assert any(item["keyword_rank"] is not None for item in body["items"])


@pytest.mark.asyncio
async def test_pagination_is_stable_and_bounded(app):
    application, _candidate, _profile, _job = app
    async with client(application) as http:
        first = await http.post("/api/search", json={"query": JOB_TEXT, "page_size": 25})
        again = await http.post("/api/search", json={"query": JOB_TEXT, "page_size": 25})
        assert first.json()["items"] == again.json()["items"]
        beyond = await http.post("/api/search", json={"query": JOB_TEXT, "offset": 200})
        assert beyond.status_code == 422
        assert beyond.json() == {"detail": "OFFSET_BEYOND_POOL"}
