"""Synthetic PostgreSQL checks for software gates on source/revocation authority."""

import os
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import psycopg
import pytest

from adapters.journal import FileJournal, JournalCheckpoint, JournalError, JournalEvent
from sync.poller import Poll, poll_once
from sync.postgres import PostgresRevocations, PostgresSourceSync
from sync.reconcile import reconcile
from sync.revoke_service import PendingRevocation, RevocationService
from sync.snapshot import (
    Observation,
    Page,
    Scope,
    Snapshot,
    SnapshotKind,
    SnapshotState,
    SourceError,
)

NOW = datetime.now(UTC)
HASH = "1" * 64
NEW_HASH = "2" * 64
SUBJECT = "9" * 64


@pytest.fixture
def connect():
    dsn = os.environ.get("VCTE_SYNC_TEST_DSN")
    if not dsn:
        pytest.skip("VCTE_SYNC_TEST_DSN points to a dedicated migrated synthetic staging database")
    settings = psycopg.conninfo.conninfo_to_dict(dsn)
    if settings.get("dbname") != "vc_talent_synthetic_sync" or not settings.get(
        "host", ""
    ).startswith("/"):
        pytest.fail("sync tests only support their named Unix-socket synthetic database")
    return lambda: psycopg.connect(dsn)


@pytest.fixture
def scope(connect):
    scope = Scope(f"fixture-{uuid4()}", "verified-scope", 1)
    with connect() as conn:
        conn.execute(
            "INSERT INTO matching.source_state(source,scope_hash,source_epoch,health,poll_trusted) VALUES (%s,%s,%s,'HEALTHY',true)",
            (scope.source, scope.fingerprint, scope.epoch),
        )
    return scope


def seed_record(conn, scope, source_ref, subject=SUBJECT):
    candidate = conn.execute(
        "INSERT INTO matching.candidate_ref DEFAULT VALUES RETURNING id"
    ).fetchone()[0]
    record = conn.execute(
        """INSERT INTO matching.source_record
           (source, source_ref, subject_hmac, candidate_id, current_hash, source_updated_at)
           VALUES (%s,%s,%s,%s,%s,%s) RETURNING id""",
        (scope.source, source_ref, subject, candidate, HASH, NOW),
    ).fetchone()[0]
    return candidate, record


class Source:
    def __init__(self, scope, pages, *, count=1, trusted=True):
        self.scope = scope
        self.pages = pages
        self.count = count
        self.trusted = trusted
        self.since = None

    @contextmanager
    def open_snapshot(self, scope, kind):
        yield Snapshot(self.scope, True, self.count, self.pages)

    @contextmanager
    def open_poll(self, scope, since):
        self.since = since
        yield Poll(self.scope, NOW + timedelta(hours=2), self.trusted, self.pages)


@pytest.mark.parametrize(
    "bad", ["missing-end", "wrong-count", "duplicate", "source-timeout", "misordered"]
)
def test_snapshot_partial(connect, scope, bad):
    with connect() as conn:
        seed_record(conn, scope, "existing")
    good = Observation("new", NOW, True, HASH)

    def pages():
        if bad == "source-timeout":
            yield Page((good,), False)
            raise SourceError("fixture HTTP timeout")
        if bad == "duplicate":
            yield Page((good, good), True)
        elif bad == "misordered":
            yield Page((good, Observation("earlier", NOW, True, HASH)), True)
        else:
            yield Page((good,), bad == "wrong-count")

    source = Source(
        scope, pages(), count=2 if bad in ("wrong-count", "duplicate", "misordered") else 1
    )
    result = reconcile(PostgresSourceSync(connect), source, scope, SnapshotKind.CONTENT)
    assert result.state is SnapshotState.FAILED
    with connect() as conn:
        assert conn.execute(
            "SELECT revoked_at FROM matching.source_record WHERE source=%s",
            (scope.source,),
        ).fetchone() == (None,)
        assert conn.execute(
            "SELECT last_content_snapshot_success FROM matching.source_state WHERE source=%s",
            (scope.source,),
        ).fetchone() == (None,)


def test_snapshot_scope_and_mass_drop(connect, scope):
    with connect() as conn:
        seed_record(conn, scope, "existing")
    repo = PostgresSourceSync(connect)
    other = Source(Scope(scope.source, "different-fingerprint", 1), [Page((), True)], count=0)
    assert reconcile(repo, other, scope, SnapshotKind.IDS).code == "SOURCE_PERMISSION_LOST"
    assert (
        reconcile(repo, Source(scope, [Page((), True)], count=0), scope, SnapshotKind.IDS).code
        == "MASS_DROP"
    )
    with connect() as conn:
        assert conn.execute(
            "SELECT health, last_id_snapshot_success FROM matching.source_state WHERE source=%s",
            (scope.source,),
        ).fetchone() == ("BLOCKED", None)
        assert conn.execute(
            "SELECT revoked_at FROM matching.source_record WHERE source=%s",
            (scope.source,),
        ).fetchone() == (None,)


def test_authoritative_backdated_change_and_stale_poll(connect, scope):
    with connect() as conn:
        candidate, source_id = seed_record(conn, scope, "fixture")
    repo = PostgresSourceSync(connect)
    old = NOW - timedelta(days=2)
    observation = Observation("fixture", old, True, NEW_HASH)
    assert (
        reconcile(
            repo,
            Source(scope, [Page((observation,), True)]),
            scope,
            SnapshotKind.CONTENT,
        ).state
        is SnapshotState.APPLIED
    )
    with connect() as conn:
        assert conn.execute(
            "SELECT current_hash FROM matching.source_record WHERE id=%s",
            (source_id,),
        ).fetchone() == (NEW_HASH,)
        assert conn.execute(
            "SELECT generation FROM matching.candidate_ref WHERE id=%s",
            (candidate,),
        ).fetchone() == (2,)
    # Stale observations cannot undo a withdrawn source or advance a partial poll.
    deletion = Observation("fixture", NOW + timedelta(minutes=1), False)
    assert poll_once(repo, Source(scope, [Page((deletion,), True)]), scope)
    watermark = repo.watermark(scope)
    assert watermark is not None
    stale = Observation("fixture", watermark[0] - timedelta(minutes=2), True, HASH)
    replay = Source(scope, [Page((stale,), False)])
    assert not poll_once(repo, replay, scope)
    assert repo.watermark(scope) == watermark
    assert replay.since == watermark[0] - timedelta(minutes=10)
    assert poll_once(repo, Source(scope, [Page((stale,), True)]), scope)
    with connect() as conn:
        assert conn.execute(
            "SELECT revoked_at IS NOT NULL FROM matching.source_record WHERE id=%s",
            (source_id,),
        ).fetchone() == (True,)


def _grant(conn, source_id):
    return conn.execute(
        """INSERT INTO matching.processing_grant
           (source_record_id, purpose, allowed_ops, legal_basis_ref, verified_by,
            valid_from, valid_to, retention_until, version)
           VALUES (%s, 'talent_matching', ARRAY['review'], 'fixture', 'fixture',
                   clock_timestamp() - interval '1 day', clock_timestamp() + interval '1 day',
                   clock_timestamp() + interval '1 day', 1)
           RETURNING id""",
        (source_id,),
    ).fetchone()[0]


def test_split_and_restore_journal(connect, scope, tmp_path):
    subject = uuid4().hex * 2
    with connect() as conn:
        conn.execute(
            """UPDATE matching.engine_state SET journal_healthy=true, journal_enable_allowed=true,
                   journal_verified_at=clock_timestamp(), journal_sequence=0, journal_digest=repeat('0',64)""",
        )
        candidate, source_id = seed_record(conn, scope, "fixture", subject)
        grant = _grant(conn, source_id)
    journal = FileJournal(
        tmp_path / "journal", keyring={"encrypt-v1": b"k" * 32}, active_key_version="encrypt-v1"
    )
    repository = PostgresRevocations(connect)

    class SplitRepository(PostgresRevocations):
        def apply(self, frames, *, enable):
            raise psycopg.OperationalError("fixture DB unavailable after journal fsync")

    def service(repo):
        return RevocationService(
            repo,
            journal,
            authorize=lambda actor, _: actor == "fixture-owner",
            identity_key_versions=frozenset({"v1"}),
        )

    event = JournalEvent(
        str(uuid4()),
        subject,
        "v1",
        f"source:{scope.source}",
        1,
        datetime.now(UTC).isoformat(),
        "REVOKE",
    )
    with pytest.raises(PendingRevocation):
        service(SplitRepository(connect)).submit("fixture-owner", event)
    with connect() as conn:
        assert conn.execute("SELECT journal_healthy FROM matching.engine_state").fetchone() == (
            False,
        )
        assert (
            conn.execute(
                "SELECT 1 FROM matching.revocation WHERE journal_id=%s",
                (event.request_id,),
            ).fetchone()
            is None
        )
    head = service(repository).watch()
    again = service(repository).submit("fixture-owner", event)
    assert again.journal_sequence == head.sequence == 1
    with connect() as conn:
        assert conn.execute("SELECT journal_healthy FROM matching.engine_state").fetchone() == (
            True,
        )
        assert conn.execute(
            "SELECT revoked_at IS NOT NULL FROM matching.processing_grant WHERE id=%s",
            (grant,),
        ).fetchone() == (True,)
        assert conn.execute(
            "SELECT generation FROM matching.candidate_ref WHERE id=%s",
            (candidate,),
        ).fetchone() == (2,)
        # Simulate a restored transaction snapshot from before this request.
        conn.execute(
            "DELETE FROM matching.revocation_event WHERE journal_id=%s", (event.request_id,)
        )
        conn.execute("DELETE FROM matching.revocation WHERE journal_id=%s", (event.request_id,))
        conn.execute("UPDATE matching.processing_grant SET revoked_at=NULL WHERE id=%s", (grant,))
        conn.execute(
            """UPDATE matching.engine_state SET journal_healthy=false,
                   journal_sequence=0, journal_digest=repeat('0',64)""",
        )
    service(repository).replay_restore(head)
    with connect() as conn:
        assert conn.execute("SELECT journal_healthy FROM matching.engine_state").fetchone() == (
            False,
        )
        assert conn.execute(
            "SELECT revoked_at IS NOT NULL FROM matching.processing_grant WHERE id=%s",
            (grant,),
        ).fetchone() == (True,)
    with pytest.raises(PermissionError):
        service(repository).resume_after_restore(head, approved=False)
    service(repository).resume_after_restore(head, approved=True)
    journal.path.unlink()
    with pytest.raises(JournalError):
        service(repository).watch()
    with connect() as conn:
        assert conn.execute("SELECT journal_healthy FROM matching.engine_state").fetchone() == (
            False,
        )
    assert JournalCheckpoint() != head


def test_source_provenance_and_freshness(connect, scope):
    alternate = Scope(f"fixture-{uuid4()}", "alternate-scope", 1)
    with connect() as conn:
        candidate, first_record = seed_record(conn, scope, "delete-me")
        for index in range(20):
            seed_record(conn, scope, f"retain-{index:02}")
        conn.execute(
            """INSERT INTO matching.source_state (
                   source, scope_hash, health, last_id_snapshot_success, last_content_snapshot_success
               ) VALUES (%s, %s, 'HEALTHY', clock_timestamp(), clock_timestamp())""",
            (alternate.source, alternate.fingerprint),
        )
        second_record = conn.execute(
            """INSERT INTO matching.source_record
               (source, source_ref, subject_hmac, candidate_id, current_hash)
               VALUES (%s, 'keep', %s, %s, %s) RETURNING id""",
            (alternate.source, SUBJECT, candidate, HASH),
        ).fetchone()[0]
        release = conn.execute(
            """INSERT INTO matching.engine_release (manifest_digest, manifest, state, approved_at)
               VALUES (%s, '{}', 'APPROVED', clock_timestamp()) RETURNING id""",
            (uuid4().hex * 2,),
        ).fetchone()[0]
        conn.execute(
            """UPDATE matching.engine_state SET active_release_id=%s, journal_healthy=true,
                   journal_verified_at=clock_timestamp()""",
            (release,),
        )
        conn.execute(
            """UPDATE matching.candidate_ref SET active=true, processing_allowed=true,
                   processing_expires_at=clock_timestamp() + interval '1 day'
               WHERE id=%s""",
            (candidate,),
        )
        grant_a = _grant(conn, first_record)
        grant_b = _grant(conn, second_record)

    def set_profile(conn, source_grants, fingerprint):
        profile_id = conn.execute(
            """INSERT INTO matching.profile_version (
                   candidate_id, content_hash, parser_version, preprocess_version, grant_fingerprint
               ) VALUES (%s, %s, 'fixture-parser', 'fixture-normalizer', %s) RETURNING id""",
            (candidate, HASH, fingerprint),
        ).fetchone()[0]
        for record_id, grant_id in source_grants:
            conn.execute(
                """INSERT INTO matching.profile_source VALUES (%s, %s, %s, %s, %s)""",
                (profile_id, candidate, record_id, grant_id, HASH),
            )
        conn.execute(
            "UPDATE matching.candidate_ref SET current_profile_version_id=%s WHERE id=%s",
            (profile_id, candidate),
        )
        return profile_id

    def eligible(conn, profile_id):
        return conn.execute(
            "SELECT matching.eligible_profile(%s, 'review')",
            (profile_id,),
        ).fetchone()[0]

    repo = PostgresSourceSync(connect)
    kept = tuple(Observation(f"retain-{index:02}", NOW, True, HASH) for index in range(20))
    initial = (Observation("delete-me", NOW, True, HASH), *kept)
    assert (
        reconcile(
            repo,
            Source(scope, [Page(initial, True)], count=21),
            scope,
            SnapshotKind.CONTENT,
        ).state
        is SnapshotState.APPLIED
    )
    assert poll_once(repo, Source(scope, [Page(initial, True)]), scope)
    with connect() as conn:
        mixed = set_profile(conn, [(first_record, grant_a), (second_record, grant_b)], "mixed")
        assert eligible(conn, mixed)

    assert (
        reconcile(
            repo,
            Source(scope, [Page(kept, True)], count=20),
            scope,
            SnapshotKind.IDS,
        ).state
        is SnapshotState.APPLIED
    )
    with connect() as conn:
        assert not eligible(conn, mixed)
        clean = set_profile(conn, [(second_record, grant_b)], "permitted")
        assert eligible(conn, clean)
        conn.execute(
            """UPDATE matching.source_state SET last_id_snapshot_success =
                   clock_timestamp() - interval '76 minutes' WHERE source=%s""",
            (alternate.source,),
        )
        assert not eligible(conn, clean)


def test_restore_cli_quarantines_until_signoff(connect, tmp_path, monkeypatch, capsys):
    import base64
    import json

    from ops.replay_deletions import main

    monkeypatch.setenv("VC_TALENT_TEST_DSN", os.environ["VCTE_SYNC_TEST_DSN"])
    key = b"z" * 32
    key_path = tmp_path / "keys"
    key_path.write_text(
        json.dumps(
            {
                "active_key_version": "encrypt-v1",
                "identity_key_versions": ["v1"],
                "journal_keys": {"encrypt-v1": base64.b64encode(key).decode("ascii")},
            }
        )
    )
    key_path.chmod(0o600)
    journal = FileJournal(
        tmp_path / "journal", keyring={"encrypt-v1": key}, active_key_version="encrypt-v1"
    )
    event = JournalEvent(
        str(uuid4()),
        uuid4().hex * 2,
        "v1",
        "subject",
        1,
        datetime.now(UTC).isoformat(),
        "REVOKE",
    )
    head = journal.append(event, required=JournalCheckpoint())[-1].checkpoint
    checkpoint = f"{head.sequence}:{head.digest}"
    with connect() as conn:
        conn.execute(
            """UPDATE matching.engine_state SET journal_healthy=true, journal_enable_allowed=true,
                   journal_verified_at=clock_timestamp(), journal_sequence=0, journal_digest=repeat('0',64)""",
        )
    settings = ["--journal", str(journal.path), "--keyring", str(key_path)]
    assert main([*settings, "restore", "--checkpoint", checkpoint]) == 0
    assert "QUARANTINED" in capsys.readouterr().out
    with connect() as conn:
        assert conn.execute("SELECT journal_healthy FROM matching.engine_state").fetchone() == (
            False,
        )
    assert main([*settings, "resume", "--checkpoint", checkpoint, "--signed-off"]) == 0
    assert main([*settings, "watch"]) == 0
    assert checkpoint in capsys.readouterr().out
    key_path.unlink()
    assert main([*settings, "watch"]) == 1
    with connect() as conn:
        assert conn.execute("SELECT journal_healthy FROM matching.engine_state").fetchone() == (
            False,
        )
