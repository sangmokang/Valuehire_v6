"""Loopback-only review routes for the synthetic staging environment."""

from ipaddress import ip_address
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from psycopg import Error as DatabaseError
from starlette.concurrency import run_in_threadpool

from . import ui
from .auth import SESSION_TTL, Sessions
from .store import ReviewStore
from .values import Feedback

_COOKIE = "vc_review"


def create_app(store: ReviewStore, sessions: Sessions, *, origin: str) -> FastAPI:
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
    async def protect_web(request: Request, call_next):
        try:
            local_client = (
                request.client is not None and ip_address(request.client.host).is_loopback
            )
        except ValueError:
            local_client = False
        if not local_client or request.headers.get("host") != parsed.netloc:
            response = JSONResponse({"detail": "Loopback access only"}, status_code=403)
        elif (
            request.method not in {"GET", "HEAD", "OPTIONS"}
            and request.headers.get("origin") != origin
        ):
            response = JSONResponse({"detail": "Invalid origin"}, status_code=403)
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

    @app.exception_handler(DatabaseError)
    async def database_unavailable(_request, _error):
        return JSONResponse({"detail": "Review temporarily unavailable"}, status_code=503)

    def require_session(request: Request):
        session = sessions.get(request.cookies.get(_COOKIE))
        if session is None:
            raise HTTPException(401, "Sign-in required")
        return session

    def csrf_check(session, supplied: str) -> None:
        if not sessions.valid_csrf(session, supplied):
            raise HTTPException(403, "Invalid request token")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request, offset: int = Query(0, ge=0, le=30000), discovery: bool = False):
        session = sessions.get(request.cookies.get(_COOKIE))
        if session is None:
            return ui.login()
        return ui.results(
            store.results(session.reviewer_id, offset, discovery), offset, discovery, session.csrf
        )

    @app.post("/login")
    async def sign_in(request: Request):
        form = await _form(request)
        result = sessions.login(form.get("credential", ""))
        if result is None:
            raise HTTPException(401, "Invalid credential or retry limit reached")
        sessions.logout(request.cookies.get(_COOKIE, ""))
        token, _ = result
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(_COOKIE, token, max_age=SESSION_TTL, httponly=True, samesite="strict")
        return response

    @app.post("/logout")
    async def sign_out(request: Request):
        session = require_session(request)
        form = await _form(request)
        csrf_check(session, form.get("csrf", ""))
        sessions.logout(request.cookies[_COOKIE])
        response = RedirectResponse("/", status_code=303)
        response.delete_cookie(_COOKIE, httponly=True, samesite="strict")
        return response

    @app.get("/api/results")
    def result_list(
        request: Request, offset: int = Query(0, ge=0, le=30000), discovery: bool = False
    ):
        session = require_session(request)
        return store.results(session.reviewer_id, offset, discovery)

    @app.get("/api/results/{result_id}")
    def result_data(request: Request, result_id: UUID):
        session = require_session(request)
        row = store.result(session.reviewer_id, result_id)
        if row is None:
            raise HTTPException(404, "Result unavailable")
        return row

    @app.get("/discovery", response_class=HTMLResponse)
    def discovery_page(
        request: Request,
        job: UUID | None = None,
        q: str = Query("", max_length=64),
        offset: int = Query(0, ge=0, le=30000),
    ):
        session = require_session(request)
        jobs = store.jobs(session.reviewer_id)
        active_job = job or (jobs[0]["job_version_id"] if jobs else None)
        results = store.discover(session.reviewer_id, active_job, q, offset) if active_job else []
        return ui.discovery(jobs, active_job, q, offset, results, session.csrf)

    @app.get("/api/discovery")
    def discovery_data(
        request: Request,
        job: UUID,
        q: str = Query("", max_length=64),
        offset: int = Query(0, ge=0, le=30000),
    ):
        session = require_session(request)
        return store.discover(session.reviewer_id, job, q, offset)

    @app.get("/results/{result_id}", response_class=HTMLResponse)
    def result_page(request: Request, result_id: UUID):
        session = require_session(request)
        return ui.detail(result_data(request, result_id), session.csrf)

    @app.post("/results/{result_id}/feedback")
    async def feedback(request: Request, result_id: UUID):
        session = require_session(request)
        form = await _form(request)
        csrf_check(session, form.pop("csrf", ""))
        try:
            form["adjustment"] = int(form.get("adjustment", "0"))
            decision = Feedback.model_validate(form)
        except (TypeError, ValueError):
            raise HTTPException(422, "Invalid review decision") from None
        review_id = await run_in_threadpool(store.record, session.reviewer_id, result_id, decision)
        if review_id is None:
            raise HTTPException(404, "Result unavailable")
        return RedirectResponse(f"/results/{result_id}", status_code=303)

    return app


async def _form(request: Request) -> dict[str, str]:
    if (
        request.headers.get("content-type", "").split(";", 1)[0]
        != "application/x-www-form-urlencoded"
    ):
        raise HTTPException(415, "Invalid form encoding")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 4096:
            raise HTTPException(413, "Form limit exceeded")
        body.extend(chunk)
    try:
        values = parse_qs(
            body.decode(), keep_blank_values=True, strict_parsing=True, max_num_fields=8
        )
        if any(len(value) != 1 for value in values.values()):
            raise ValueError("duplicate field")
    except (ValueError, UnicodeError):
        raise HTTPException(422, "Invalid form") from None
    return {name: value[0] for name, value in values.items()}
