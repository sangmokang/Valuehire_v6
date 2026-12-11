"""Bounded parsing of a single authorized source document."""

import json
import os
import shutil
import stat
import subprocess
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from time import monotonic

from ingestion.grant_gate import ProcessingGrant, require_grant

PARSER_VERSION = "1"
MAX_FILE_BYTES = 20 * 1024**2
PARSE_TIMEOUT_SECONDS = 30
MAX_RSS_KIB = 1024**2


@dataclass(frozen=True, slots=True)
class Block:
    page: int | None
    number: int
    text: str


@dataclass(frozen=True, slots=True)
class ParsedDocument:
    source_record_id: str
    grant_version: int
    content_hash: str
    parser_version: str
    blocks: tuple[Block, ...]
    quality_flags: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RecordMapping:
    """Explicit fields retained for a source-specific, single-record export."""

    identity_field: str
    identity_value: str
    text_fields: tuple[str, ...]
    date_fields: tuple[str, ...] = ()
    url_fields: tuple[str, ...] = ()


class ParseError(ValueError):
    """A bounded error code safe to report without including source data."""


def _isolated_command() -> list[str]:
    interpreter = Path(sys.executable).absolute()
    script = Path(__file__).with_name("_parse_worker.py").resolve()
    worker = [str(interpreter), "-I", "-B", str(script)]
    runtime_paths = {str(Path(prefix).resolve()) for prefix in (sys.base_prefix, sys.prefix)}
    # uv can inject a separately installed dependency overlay via site-packages.
    for entry in sys.path:
        path = Path(entry)
        if path.is_absolute() and path.parts[-3:] == (
            "lib",
            f"python{sys.version_info.major}.{sys.version_info.minor}",
            "site-packages",
        ):
            runtime_paths.add(str(path.resolve()))
    sandbox = Path("/usr/bin/sandbox-exec")
    if sys.platform == "darwin" and sandbox.is_file():
        read_rules = [
            f"(subpath {json.dumps(path)})"
            for path in ["/System", "/usr/lib", "/private/var/db/dyld", *sorted(runtime_paths)]
        ]
        read_rules.extend(
            f"(literal {json.dumps(str(path))})"
            for path in (script, interpreter, interpreter.resolve(), Path("/dev/null"), Path("/"))
        )
        profile = " ".join(
            [
                "(version 1)",
                "(deny default)",
                f"(allow file-read* file-map-executable {' '.join(read_rules)})",
                (
                    f"(allow process-exec (literal {json.dumps(str(interpreter))}) "
                    f"(literal {json.dumps(str(interpreter.resolve()))}))"
                ),
                "(allow file-read-metadata)",
                "(allow sysctl-read)",
            ]
        )
        return [str(sandbox), "-p", profile, *worker]

    bwrap = shutil.which("bwrap")
    if sys.platform == "linux" and bwrap:
        mount_args = []
        for path in sorted({"/lib", "/lib64", "/usr/lib", *sorted(runtime_paths), str(script)}):
            mount_args.extend(["--ro-bind-try", path, path])
        return [
            bwrap,
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            *mount_args,
            "--",
            *worker,
        ]
    raise ParseError("PARSER_SANDBOX_UNAVAILABLE")


def _run_isolated(command: list[str], request: bytes) -> bytes:
    deadline = monotonic() + PARSE_TIMEOUT_SECONDS
    with subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd="/",
        env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"},
    ) as process:
        try:
            if sys.platform == "darwin":
                output = _monitor_macos(process, request, deadline)
            else:
                output, _ = process.communicate(request, timeout=PARSE_TIMEOUT_SECONDS)
            if process.returncode != 0:
                raise ParseError("PARSER_PROCESS_FAILED")
            return output
        finally:
            if process.poll() is None:
                process.kill()


def _monitor_macos(
    process: subprocess.Popen[bytes],
    request: bytes,
    deadline: float,
) -> bytes:
    pending: bytes | None = request
    while (remaining := deadline - monotonic()) > 0:
        try:
            output, _ = process.communicate(pending, timeout=min(0.1, remaining))
            return output
        except subprocess.TimeoutExpired:
            pending = None
        # macOS rejects setrlimit(RLIMIT_AS). Bound sampled resident memory externally.
        try:
            result = subprocess.run(
                ["/bin/ps", "-o", "rss=", "-p", str(process.pid)],
                capture_output=True,
                check=False,
                timeout=0.1,
            )
            if process.poll() is not None:
                continue
            rss = int(result.stdout) if result.returncode == 0 else None
        except (ValueError, subprocess.TimeoutExpired):
            raise ParseError("PARSER_MEMORY_MONITOR_FAILED") from None
        if rss is None:
            raise ParseError("PARSER_MEMORY_MONITOR_FAILED")
        if rss > MAX_RSS_KIB:
            raise ParseError("PARSER_MEMORY_LIMIT")
    raise ParseError("PARSER_TIMEOUT")


def parse_document(
    path: Path,
    *,
    source_record_id: str,
    grant: ProcessingGrant | None,
    purpose: str,
    now: datetime | None = None,
    mapping: RecordMapping | None = None,
    expected_content_hash: str | None = None,
) -> ParsedDocument:
    timestamp = now if now is not None else datetime.now(UTC)
    require_grant(
        grant,
        source_record_id=source_record_id,
        purpose=purpose,
        operation="parse",
        now=timestamp,
    )
    assert grant is not None

    kind = path.suffix.lower()
    if kind not in {".csv", ".json", ".pdf", ".docx"}:
        raise ParseError("UNSUPPORTED_FORMAT")
    if kind in {".csv", ".json"} and mapping is None:
        raise ParseError("SOURCE_MAPPING_REQUIRED")

    command = _isolated_command()
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, "rb") as source:
            info = os.fstat(source.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_FILE_BYTES:
                raise ParseError("FILE_LIMIT")
            data = source.read(MAX_FILE_BYTES + 1)
            if len(data) > MAX_FILE_BYTES:
                raise ParseError("FILE_LIMIT")
    except OSError:
        raise ParseError("FILE_READ_FAILED") from None

    content_hash = sha256(data).hexdigest()
    if expected_content_hash is not None and content_hash != expected_content_hash:
        raise ParseError("SOURCE_HASH_MISMATCH")

    header = json.dumps(
        {
            "kind": kind,
            "mapping": {
                "identity_field": mapping.identity_field,
                "identity_value": mapping.identity_value,
                "text_fields": mapping.text_fields,
                "date_fields": mapping.date_fields,
                "url_fields": mapping.url_fields,
            }
            if mapping
            else None,
        }
    ).encode("utf-8")
    if len(header) > 16 * 1024:
        raise ParseError("SOURCE_MAPPING_INVALID")
    try:
        output = _run_isolated(command, header + b"\n" + data)
    except subprocess.TimeoutExpired:
        raise ParseError("PARSER_TIMEOUT") from None
    except OSError:
        raise ParseError("PARSER_SANDBOX_UNAVAILABLE") from None

    parsed_at = datetime.now(UTC) if now is None else now
    require_grant(
        grant,
        source_record_id=source_record_id,
        purpose=purpose,
        operation="parse",
        now=parsed_at,
    )
    try:
        response = json.loads(output)
        if "error" in response:
            raise ParseError(response["error"])
        return ParsedDocument(
            source_record_id,
            grant.version,
            content_hash,
            PARSER_VERSION,
            tuple(Block(*block) for block in response["blocks"]),
            tuple(response["flags"]),
        )
    except (TypeError, KeyError, json.JSONDecodeError):
        raise ParseError("PARSER_PROTOCOL_ERROR") from None
