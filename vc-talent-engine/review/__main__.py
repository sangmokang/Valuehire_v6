"""Run the review UI against a local synthetic database."""

import json
import os
from contextlib import contextmanager
from threading import BoundedSemaphore
from uuid import UUID

import psycopg
import uvicorn

from adapters.db import synthetic_connection

from .api import create_app
from .auth import Sessions
from .store import ReviewStore


def main() -> None:
    dsn = os.environ.get("VC_TALENT_REVIEW_DSN", "")
    try:
        db_options = "-c statement_timeout=5000 -c lock_timeout=2000"
        port = int(os.environ.get("VC_TALENT_REVIEW_PORT", "8751"))
        credentials = json.loads(os.environ.get("VC_TALENT_REVIEW_CREDENTIALS", "{}"))
        sessions = Sessions({UUID(reviewer): digest for reviewer, digest in credentials.items()})
        with synthetic_connection(dsn, options=db_options) as connection:
            valid_role = connection.execute("""
                SELECT inet_server_addr() IS NULL
                       AND pg_has_role(current_user, 'matching_review_backend', 'MEMBER')
                       AND NOT has_table_privilege(current_user, 'matching.evidence', 'SELECT')
                       AND NOT rolsuper AND NOT rolbypassrls AND NOT rolcreaterole
                FROM pg_catalog.pg_roles WHERE rolname = current_user
            """).fetchone()
            if not valid_role or not valid_role[0]:
                raise ValueError
        db_slot = BoundedSemaphore(1)

        @contextmanager
        def connect():
            if not db_slot.acquire(timeout=1):
                raise psycopg.OperationalError("review database busy")
            try:
                with synthetic_connection(dsn, options=db_options) as connection:
                    yield connection
            finally:
                db_slot.release()

        app = create_app(ReviewStore(connect), sessions, origin=f"http://127.0.0.1:{port}")
    except (ValueError, TypeError, AttributeError, psycopg.Error):
        raise SystemExit("Invalid synthetic review configuration") from None
    uvicorn.run(
        app,
        host="127.0.0.1",
        port=port,
        access_log=False,
        proxy_headers=False,
        limit_concurrency=16,
    )


if __name__ == "__main__":
    main()
