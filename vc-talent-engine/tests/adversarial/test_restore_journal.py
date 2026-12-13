from datetime import UTC, datetime
from uuid import uuid4

import pytest

from adapters.journal import (
    FileJournal,
    JournalCheckpoint,
    JournalError,
    JournalEvent,
    subject_hmac,
)


def test_key_rotation_missing_history_and_tail_checkpoint(tmp_path):
    path = tmp_path / "encrypted-events"
    identity = subject_hmac(
        namespace="fixtures",
        stable_id="synthetic-id",
        identity_key_version="identity_v1",
        identity_key=b"i" * 32,
    )
    assert identity == subject_hmac(
        namespace="fixtures",
        stable_id="synthetic-id",
        identity_key_version="identity_v1",
        identity_key=b"i" * 32,
    )
    start = JournalCheckpoint()
    first = JournalEvent(
        str(uuid4()),
        identity,
        "identity_v1",
        "subject",
        1,
        datetime.now(UTC).isoformat(),
        "REVOKE",
    )
    second = JournalEvent(
        str(uuid4()),
        identity,
        "identity_v1",
        "subject",
        2,
        datetime.now(UTC).isoformat(),
        "SUPERSEDE",
        str(uuid4()),
    )
    v1 = FileJournal(path, keyring={"v1": b"1" * 32}, active_key_version="v1")
    prefix = v1.append(first, required=start)
    original_bytes = path.read_bytes()
    assert identity.encode() not in original_bytes
    v2 = FileJournal(path, keyring={"v1": b"1" * 32, "v2": b"2" * 32}, active_key_version="v2")
    frames = v2.append(second, required=prefix[-1].checkpoint)
    assert [frame.event for frame in frames] == [first, second]
    missing = FileJournal(path, keyring={"v2": b"2" * 32}, active_key_version="v2")
    with pytest.raises(JournalError):
        missing.read(required=frames[-1].checkpoint)
    path.write_bytes(original_bytes)
    with pytest.raises(JournalError):
        v2.read(required=frames[-1].checkpoint)
    corrupt = bytearray(original_bytes)
    # The AES-GCM nonce is random: if byte 25 already holds 'x' the write is a
    # no-op and the read legitimately succeeds (observed 1/64 flake in CI).
    corrupt[25] = ord("x") if corrupt[25] != ord("x") else ord("y")
    path.write_bytes(corrupt)
    with pytest.raises(JournalError):
        v2.read(required=start)
