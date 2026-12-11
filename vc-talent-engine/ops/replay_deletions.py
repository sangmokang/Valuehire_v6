"""Replay or check a revocation journal against isolated synthetic PostgreSQL."""

import argparse
import base64
import json
import os
import re
import stat
import sys
import time
from pathlib import Path

from psycopg import Error

from adapters.db import synthetic_connection
from adapters.journal import FileJournal, JournalCheckpoint, JournalError
from sync.postgres import PostgresRevocations
from sync.revoke_service import RevocationService

_MAX_KEYRING_BYTES = 16_384


def _load_service(
    repository: PostgresRevocations,
    journal_path: Path,
    key_path: Path,
) -> RevocationService:
    with os.fdopen(os.open(key_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as keys:
        info = os.fstat(keys.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or info.st_mode & 0o077
            or info.st_size > _MAX_KEYRING_BYTES
        ):
            raise ValueError("invalid keyring file permissions or size")
        content = keys.read(_MAX_KEYRING_BYTES + 1)
        if len(content) > _MAX_KEYRING_BYTES:
            raise ValueError("invalid keyring file size")
        config = json.loads(content)
    if not isinstance(config, dict) or set(config) != {
        "active_key_version",
        "journal_keys",
        "identity_key_versions",
    }:
        raise ValueError("invalid keyring file structure")
    versions = config["identity_key_versions"]
    if (
        not isinstance(versions, list)
        or not versions
        or not all(
            isinstance(version, str) and re.fullmatch("[A-Za-z0-9_-]{1,40}", version)
            for version in versions
        )
    ):
        raise ValueError("invalid identity key history")
    keyring = {
        version: base64.b64decode(value, validate=True)
        for version, value in config["journal_keys"].items()
    }
    journal = FileJournal(
        journal_path, keyring=keyring, active_key_version=config["active_key_version"]
    )
    return RevocationService(
        repository,
        journal,
        authorize=lambda actor, event: False,
        identity_key_versions=frozenset(versions),
    )


def _parse_checkpoint(value: str) -> JournalCheckpoint:
    match = re.fullmatch(r"(0|[1-9][0-9]{0,17}):([0-9a-f]{64})", value)
    if not match:
        raise argparse.ArgumentTypeError("expected journal sequence and hexadecimal digest")
    return JournalCheckpoint(int(match.group(1)), match.group(2))


def _watch(service: RevocationService, *, interval: int, loop: bool) -> int:
    last_head = None
    last_failed = False
    while True:
        try:
            head = service.watch()
            if head != last_head or last_failed:
                print(f"{head.sequence}:{head.digest}", flush=True)
            last_head, last_failed = head, False
        except (JournalError, Error):
            if not last_failed:
                print("JOURNAL_WATCH_UNHEALTHY", file=sys.stderr, flush=True)
            last_failed = True
        if not loop:
            return int(last_failed)
        time.sleep(interval)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--journal", type=Path, required=True)
    parser.add_argument("--keyring", type=Path, required=True)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("watch")
    loop = commands.add_parser("watch-loop")
    loop.add_argument("--interval", type=int, default=30, choices=range(5, 61), metavar="5..60")
    restore = commands.add_parser("restore")
    restore.add_argument("--checkpoint", type=_parse_checkpoint, required=True)
    resume = commands.add_parser("resume")
    resume.add_argument("--checkpoint", type=_parse_checkpoint, required=True)
    resume.add_argument("--signed-off", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        dsn = os.environ["VC_TALENT_TEST_DSN"]
        repository = PostgresRevocations(lambda: synthetic_connection(dsn))
        try:
            service = _load_service(repository, args.journal, args.keyring)
        except (JournalError, OSError, KeyError, AttributeError, TypeError, ValueError):
            with repository.serialize():
                repository.quarantine(restore=args.command in ("restore", "resume"))
            raise
        if args.command == "watch":
            return _watch(service, interval=30, loop=False)
        if args.command == "watch-loop":
            return _watch(service, interval=args.interval, loop=True)
        if args.command == "restore":
            service.replay_restore(args.checkpoint)
            print("JOURNAL_REPLAYED_RESTORE_QUARANTINED")
        else:
            service.resume_after_restore(args.checkpoint, approved=args.signed_off)
            print("JOURNAL_RESTORE_SIGNED_OFF")
    except (JournalError, Error, OSError, KeyError, AttributeError, TypeError, ValueError):
        print("JOURNAL_OPERATION_FAILED", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
