"""Run the synthetic search API against a local synthetic database."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from threading import BoundedSemaphore

import psycopg
import uvicorn

from adapters.db import synthetic_connection
from adapters.ollama import Model, Ollama
from benchmark.database import PREPROCESS

from .api import create_app


def main() -> None:
    dsn = os.environ.get("VC_TALENT_SEARCH_DSN", "")
    port = int(os.environ.get("VC_TALENT_SEARCH_PORT", "8752"))
    preprocess = os.environ.get("VC_TALENT_SEARCH_PREPROCESS", PREPROCESS)
    manifest = json.loads(Path("config/release_manifest.json").read_text())
    ollama = Ollama(
        os.environ.get("VC_TALENT_OLLAMA_URL", "http://127.0.0.1:11435"),
        manifest["ollama_version"],
        Model(**manifest["chat_model"]),
        Model(**manifest["embedding_model"]),
    )
    db_slot = BoundedSemaphore(1)

    @contextmanager
    def connect():
        if not db_slot.acquire(timeout=2):
            raise psycopg.OperationalError("search database busy")
        try:
            with synthetic_connection(
                dsn, options="-c statement_timeout=30000 -c lock_timeout=2000"
            ) as connection:
                yield connection
        finally:
            db_slot.release()

    try:
        with connect() as connection:
            isolated = connection.execute(
                "SELECT inet_server_addr() IS NULL"
                " AND starts_with(current_database(), 'vc_talent_synthetic')"
            ).fetchone()[0]
        if not isolated:
            raise ValueError
    except (ValueError, TypeError, AttributeError, psycopg.Error):
        raise SystemExit("Invalid synthetic search configuration") from None

    async def embed(query: str) -> list[float]:
        (vector,), _ = await ollama.embed([query], query=True)
        return vector

    app = create_app(
        connect,
        embed,
        origin=f"http://127.0.0.1:{port}",
        digest=ollama.embedding_model.digest,
        preprocess=preprocess,
    )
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
