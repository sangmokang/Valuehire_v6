"""Approve or close Golden Sample jobs in an isolated synthetic database."""

import argparse
import json
import os
import sys
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from psycopg import Error

from adapters.db import synthetic_connection
from evaluation.rules import Rubric
from workers.jobs import approve_job, close_job


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    approve = commands.add_parser("approve")
    approve.add_argument("--approver", type=UUID, required=True)
    approve.add_argument("--jd-file", type=Path, required=True)
    approve.add_argument("--rubric-file", type=Path, required=True)
    approve.add_argument("--job-id", type=UUID)
    close = commands.add_parser("close")
    close.add_argument("--approver", type=UUID, required=True)
    close.add_argument("--job-id", type=UUID, required=True)
    args = parser.parse_args(argv)
    try:
        dsn = os.environ["VC_TALENT_TEST_DSN"]

        def connect():
            return synthetic_connection(dsn)

        if args.command == "approve":
            job = approve_job(
                connect,
                approver_id=args.approver,
                jd_text=args.jd_file.read_text(encoding="utf-8"),
                rubric=Rubric.model_validate_json(args.rubric_file.read_bytes()),
                job_id=args.job_id,
            )
            result = asdict(job)
        else:
            result = {
                "closed": close_job(connect, job_id=args.job_id, approver_id=args.approver),
            }
    except (ValueError, KeyError, OSError, Error):
        print("SYNTHETIC_JOB_CHANGE_FAILED", file=sys.stderr)
        return 1
    print(json.dumps(result, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
