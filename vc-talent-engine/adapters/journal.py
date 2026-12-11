"""Encrypted, integrity-checked filesystem journal for isolated staging."""

import base64
import binascii
import fcntl
import hashlib
import hmac
import json
import os
import re
import stat
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal
from uuid import UUID

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

_EMPTY_DIGEST = "0" * 64
_HEX64 = re.compile(r"[0-9a-f]{64}")
_KEY_VERSION = re.compile(r"[A-Za-z0-9_-]{1,40}")
_SCOPE = re.compile(r"subject|source:[A-Za-z0-9_.-]{1,100}")
_MAX_FRAME = 4096
_MAX_JOURNAL = 32 * 1024 * 1024


class JournalError(Exception):
    """The journal cannot prove the durability or identity of an event."""


def _canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode(
        "ascii"
    )


def subject_hmac(
    *,
    namespace: str,
    stable_id: str,
    identity_key_version: str,
    identity_key: bytes,
) -> str:
    """Canonical identity with an explicit namespace and version."""
    if not namespace or not stable_id or not _KEY_VERSION.fullmatch(identity_key_version):
        raise ValueError("invalid identity")
    if len(identity_key) < 32:
        raise ValueError("identity key must be at least 32 bytes")
    payload = _canonical(["vc-talent-engine:identity", identity_key_version, namespace, stable_id])
    return hmac.new(identity_key, payload, hashlib.sha256).hexdigest()


@dataclass(frozen=True)
class JournalEvent:
    request_id: str
    subject_hmac: str
    identity_key_version: str
    scope: str
    generation: int
    effective_at: str
    operation: Literal["REVOKE", "SUPERSEDE"]
    grant_ref: str | None = None

    def validate(self) -> None:
        if str(UUID(self.request_id)) != self.request_id:
            raise ValueError("invalid request ID")
        if not _HEX64.fullmatch(self.subject_hmac) or not _KEY_VERSION.fullmatch(
            self.identity_key_version
        ):
            raise ValueError("invalid identity")
        if (
            not _SCOPE.fullmatch(self.scope)
            or type(self.generation) is not int
            or not 0 < self.generation < 2**63
        ):
            raise ValueError("invalid scope or generation")
        if datetime.fromisoformat(self.effective_at).utcoffset() is None:
            raise ValueError("effective time must include a timezone")
        if self.operation not in ("REVOKE", "SUPERSEDE"):
            raise ValueError("invalid operation")
        if self.operation == "SUPERSEDE":
            if not self.grant_ref or str(UUID(self.grant_ref)) != self.grant_ref:
                raise ValueError("supersession requires verified grant reference")
        elif self.grant_ref is not None:
            raise ValueError("revocation cannot carry a grant reference")


@dataclass(frozen=True)
class JournalCheckpoint:
    sequence: int = 0
    digest: str = _EMPTY_DIGEST


@dataclass(frozen=True)
class JournalFrame:
    checkpoint: JournalCheckpoint
    event: JournalEvent


def verify_checkpoint(frames: tuple[JournalFrame, ...], checkpoint: JournalCheckpoint) -> None:
    if checkpoint.sequence == 0 and checkpoint.digest == _EMPTY_DIGEST:
        return
    if (
        checkpoint.sequence <= 0
        or checkpoint.sequence > len(frames)
        or frames[checkpoint.sequence - 1].checkpoint != checkpoint
    ):
        raise JournalError("journal checkpoint missing or inconsistent")


class FileJournal:
    """AES-GCM encrypted frames, ordered and chained by digest."""

    def __init__(self, path: Path, *, keyring: Mapping[str, bytes], active_key_version: str):
        if active_key_version not in keyring or any(
            not _KEY_VERSION.fullmatch(version) or len(key) != 32
            for version, key in keyring.items()
        ):
            raise ValueError("journal needs a valid active 256-bit key and historical keyring")
        self.path = path
        self.keyring = dict(keyring)
        self.active_key_version = active_key_version

    @contextmanager
    def _open(self, *, create: bool = False) -> Iterator:
        if not hasattr(os, "O_NOFOLLOW"):
            raise JournalError("journal platform requires no-follow file support")
        flags = os.O_RDWR | os.O_APPEND if create else os.O_RDONLY
        try:
            if create:
                flags |= os.O_CREAT
            fd = os.open(self.path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            with os.fdopen(fd, "a+b" if create else "rb") as stream:
                info = os.fstat(stream.fileno())
                if (
                    not stat.S_ISREG(info.st_mode)
                    or info.st_uid != os.getuid()
                    or info.st_mode & 0o077
                ):
                    raise JournalError(
                        "journal file must be private and owned by this process user"
                    )
                fcntl.flock(stream, (fcntl.LOCK_EX if create else fcntl.LOCK_SH) | fcntl.LOCK_NB)
                if os.fstat(stream.fileno()).st_size > _MAX_JOURNAL:
                    raise JournalError("journal exceeds configured staging bound")
                stream.seek(0)
                yield stream
        except OSError as error:
            raise JournalError("journal storage unavailable") from error

    def _read(self, stream) -> tuple[JournalFrame, ...]:
        frames = []
        ids = set()
        previous = JournalCheckpoint()
        while line := stream.readline(_MAX_FRAME):
            try:
                if not line.endswith(b"\n"):
                    raise ValueError
                envelope = json.loads(line)
                header = envelope["header"]
                if (
                    header["sequence"] != previous.sequence + 1
                    or header["previous"] != previous.digest
                ):
                    raise ValueError
                key = self.keyring[header["key_version"]]
                nonce = base64.b64decode(envelope["nonce"], validate=True)
                encrypted = base64.b64decode(envelope["encrypted"], validate=True)
                plaintext = AESGCM(key).decrypt(nonce, encrypted, _canonical(header))
                event = JournalEvent(**json.loads(plaintext))
                event.validate()
                if event.request_id in ids:
                    raise ValueError
                ids.add(event.request_id)
            except (
                InvalidTag,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                binascii.Error,
            ) as error:
                raise JournalError("journal frame integrity validation failed") from error
            previous = JournalCheckpoint(header["sequence"], hashlib.sha256(line).hexdigest())
            frames.append(JournalFrame(previous, event))
        return tuple(frames)

    def read(self, *, required: JournalCheckpoint) -> tuple[JournalFrame, ...]:
        with self._open() as stream:
            frames = self._read(stream)
            verify_checkpoint(frames, required)
            return frames

    def append(
        self, event: JournalEvent, *, required: JournalCheckpoint
    ) -> tuple[JournalFrame, ...]:
        event.validate()
        with self._open(create=True) as stream:
            frames = self._read(stream)
            verify_checkpoint(frames, required)
            for frame in frames:
                if frame.event.request_id == event.request_id:
                    if frame.event != event:
                        raise JournalError("journal request ID already used")
                    # A retry may follow a lost fsync acknowledgement.
                    self._durable(stream)
                    return frames
            for frame in frames:
                previous_event = frame.event
                if (
                    previous_event.subject_hmac == event.subject_hmac
                    and previous_event.identity_key_version == event.identity_key_version
                    and previous_event.scope == event.scope
                    and previous_event.generation == event.generation
                ):
                    raise JournalError("journal generation already used")
            previous = frames[-1].checkpoint if frames else JournalCheckpoint()
            header = {
                "key_version": self.active_key_version,
                "previous": previous.digest,
                "sequence": previous.sequence + 1,
            }
            nonce = os.urandom(12)
            key = self.keyring[self.active_key_version]
            encrypted = AESGCM(key).encrypt(nonce, _canonical(asdict(event)), _canonical(header))
            frame = (
                _canonical(
                    {
                        "header": header,
                        "nonce": base64.b64encode(nonce).decode("ascii"),
                        "encrypted": base64.b64encode(encrypted).decode("ascii"),
                    }
                )
                + b"\n"
            )
            if (
                len(frame) > _MAX_FRAME
                or os.fstat(stream.fileno()).st_size + len(frame) > _MAX_JOURNAL
            ):
                raise JournalError("journal exceeds configured staging bound")
            stream.write(frame)
            self._durable(stream)
            checkpoint = JournalCheckpoint(header["sequence"], hashlib.sha256(frame).hexdigest())
            return (*frames, JournalFrame(checkpoint, event))

    def _durable(self, stream) -> None:
        stream.flush()
        os.fsync(stream.fileno())
        parent = os.open(self.path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(parent)
        finally:
            os.close(parent)
