"""Purge database derivatives for one applied synthetic revocation request."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Callable
from typing import Any
from uuid import UUID

from psycopg import Connection, Error

from adapters.db import synthetic_connection


def purge_derivatives(
    connect: Callable[[], Connection[Any]], request_id: UUID, *, max_profiles: int = 25
) -> tuple[int, str]:
    if not 1 <= max_profiles <= 100:
        raise ValueError("max_profiles must be between 1 and 100")
    for removed in range(max_profiles):
        with connect() as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '20s'")
            conn.execute("SET LOCAL lock_timeout = '5s'")
            row = conn.execute(
                "SELECT matching.purge_revoked_profile(%s)", (request_id,)
            ).fetchone()
            if row is None:
                raise RuntimeError("missing purge result")
            status = row[0]
        if status != "PURGED_PROFILE":
            return removed, status
    return max_profiles, "BATCH_LIMIT"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request_id", type=UUID)
    parser.add_argument("--max-profiles", type=int, default=25, metavar="1..100")
    args = parser.parse_args(argv)
    try:
        dsn = os.environ["VC_TALENT_TEST_DSN"]
        count, status = purge_derivatives(
            lambda: synthetic_connection(dsn), args.request_id, max_profiles=args.max_profiles
        )
    except (Error, ValueError, KeyError):
        print("SYNTHETIC_PURGE_FAILED", file=sys.stderr)
        return 1
    print(json.dumps({"profiles_removed": count, "status": status}))
    return 0 if status in {"COMPLETE", "BATCH_LIMIT"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
