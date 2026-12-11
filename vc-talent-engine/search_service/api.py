"""Loopback-only search routes for the synthetic staging environment."""

import json
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from ipaddress import ip_address
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import Connection
from psycopg import Error as DatabaseError
from starlette.concurrency import run_in_threadpool

from adapters.ollama import InferenceError
from retrieval.hybrid import forward

from .contract import parse_search_request, result_payload

MAX_BODY_BYTES = 65536

Connect = Callable[[], AbstractContextManager[Connection]]
Embed = Callable[[str], Awaitable[list[float]]]


def create_app(connect: Connect, embed: Embed, *, origin: str, digest: str, preprocess: str) -> FastAPI:
    parsed = urlsplit(origin)
    if (
        parsed.scheme != "http"
        or parsed.hostname != "127.0.0.1"
        or not parsed.port
        or origin != f"http://127.0.0.1:{parsed.port}"
    ):
        raise ValueError("a literal 127.0.0.1 HTTP origin is required")

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def protect(request: Request, call_next):
        try:
            local_client = (
                request.client is not None and ip_address(request.client.host).is_loopback
            )
        except ValueError:
            local_client = False
        if not local_client or request.headers.get("host") != parsed.netloc:
            response = JSONResponse({"detail": "Loopback access only"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Content-Security-Policy"] = (
            "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
            "base-uri 'none'; frame-ancestors 'none'"
        )
        return response

    @app.exception_handler(ValueError)
    async def invalid_request(_request, error):
        return JSONResponse({"detail": str(error)}, status_code=422)

    @app.exception_handler(DatabaseError)
    async def database_unavailable(_request, _error):
        return JSONResponse({"detail": "SEARCH_DATABASE_UNAVAILABLE"}, status_code=503)

    @app.exception_handler(InferenceError)
    async def inference_unavailable(_request, _error):
        return JSONResponse({"detail": "LOCAL_INFERENCE_FAILED"}, status_code=503)

    @app.get("/health")
    def health():
        with connect() as connection:
            connection.execute("SELECT 1").fetchone()
        return {
            "status": "ok",
            "db": "up",
            "service": "vc-talent-search",
            "model_digest": digest,
            "preprocess_version": preprocess,
        }

    @app.post("/api/search")
    async def search(request: Request):
        if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
            return JSONResponse({"detail": "JSON required"}, status_code=415)
        body = await request.body()
        if len(body) > MAX_BODY_BYTES:
            return JSONResponse({"detail": "BODY_TOO_LARGE"}, status_code=413)
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeError):
            return JSONResponse({"detail": "INVALID_BODY"}, status_code=422)
        parsed_request = parse_search_request(payload)
        vector = await embed(parsed_request.query)

        def retrieve() -> list:
            with connect() as connection:
                return forward(
                    connection,
                    query=vector,
                    digest=digest,
                    preprocess=preprocess,
                    search=parsed_request.query,
                    approved_aliases={},
                )

        ranks = await run_in_threadpool(retrieve)
        return result_payload(
            ranks,
            request=parsed_request,
            digest=digest,
            preprocess=preprocess,
            retrieved_at=datetime.now(UTC),
        )

    return app
