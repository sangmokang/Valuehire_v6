"""PostgreSQL staging repository for validated source observations."""

from contextlib import contextmanager
from datetime import datetime
from uuid import UUID

from psycopg.errors import UniqueViolation

from sync.poller import Cursor
from sync.snapshot import (
    InvalidSnapshot,
    Observation,
    Scope,
    SnapshotKind,
    SnapshotState,
    SyncResult,
    mass_drop,
)


class SyncBusy(Exception):
    """Another worker holds the authority writer lock."""


class ScopeMismatch(Exception):
    """The configured source scope no longer matches the registered authority."""


def _execute_scope(conn, query: str, scope: Scope):
    return conn.execute(query, (scope.source, scope.fingerprint, scope.epoch))


def _hold_candidates(conn, source: str) -> None:
    conn.execute(
        """SELECT c.id FROM matching.candidate_ref c
           WHERE EXISTS (SELECT 1 FROM matching.source_record s
                         WHERE s.candidate_id = c.id AND s.source = %s)
           ORDER BY c.id FOR UPDATE""",
        (source,),
    ).fetchall()


def _invalidate_candidates(conn, candidate_ids: set[UUID], cause: str) -> None:
    if not candidate_ids:
        return
    conn.execute(
        """WITH invalidated AS (
               UPDATE matching.candidate_ref
               SET current_profile_version_id = NULL, generation = generation + 1,
                   updated_at = clock_timestamp()
               WHERE id = ANY(%s) RETURNING id, generation
           )
           INSERT INTO matching.rebuild_request(candidate_id, generation, cause)
           SELECT id, generation, %s FROM invalidated""",
        (list(candidate_ids), cause),
    )


class PostgresSourceSync:
    """Stores pages independently and applies only complete validated runs."""

    def __init__(self, connect):
        self.connect = connect

    @contextmanager
    def serialize(self, scope: Scope):
        # Keep the dedicated session open while the source transaction streams.
        with self.connect() as conn:
            acquired = conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended(%s, 0))",
                ("vc-source:" + scope.source,),
            ).fetchone()[0]
            conn.commit()
            if not acquired:
                raise SyncBusy("source synchronization already active")
            try:
                yield
            finally:
                conn.execute(
                    "SELECT pg_advisory_unlock(hashtextextended(%s, 0))",
                    ("vc-source:" + scope.source,),
                )

    def begin_snapshot(self, scope: Scope, kind: SnapshotKind) -> UUID:
        return self._begin(scope, "ID_SNAPSHOT" if kind is SnapshotKind.IDS else "CONTENT_SNAPSHOT")

    def begin_poll(self, scope: Scope) -> UUID:
        return self._begin(scope, "POLL")

    def _begin(self, scope: Scope, kind: str) -> UUID:
        with self.connect() as conn:
            result = conn.execute(
                """INSERT INTO matching.sync_run
                   (source, scope_hash, source_epoch, type, snapshot_started_at)
                   SELECT source, scope_hash, source_epoch, %s, clock_timestamp()
                   FROM matching.source_state
                   WHERE source = %s AND scope_hash = %s AND source_epoch = %s
                   RETURNING id""",
                (kind, scope.source, scope.fingerprint, scope.epoch),
            ).fetchone()
            if result is None:
                conn.execute(
                    "UPDATE matching.source_state SET health = 'BLOCKED' WHERE source = %s",
                    (scope.source,),
                )
        if result is None:
            raise ScopeMismatch("source scope is unknown or changed")
        return result[0]

    def add_poll_page(self, run: UUID, rows: tuple[Observation, ...]) -> None:
        self.add_snapshot_page(run, rows)

    def add_snapshot_page(self, run: UUID, rows: tuple[Observation, ...]) -> None:
        if not rows:
            return
        try:
            with self.connect() as conn, conn.cursor() as cursor:
                cursor.executemany(
                    """INSERT INTO matching.ledger_snapshot
                       (run_id, source_ref, source_updated_at, active, content_hash, source_sequence)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    [
                        (
                            run,
                            row.source_ref,
                            row.updated_at,
                            row.active,
                            row.content_hash,
                            row.sequence,
                        )
                        for row in rows
                    ],
                )
        except UniqueViolation as error:
            raise InvalidSnapshot("DUPLICATE_SOURCE_REF") from error

    def _lock_scope(self, conn, scope: Scope) -> None:
        conn.execute("SELECT singleton FROM matching.engine_state WHERE singleton FOR UPDATE")
        _hold_candidates(conn, scope.source)
        found = _execute_scope(
            conn,
            """SELECT source FROM matching.source_state
               WHERE source = %s AND scope_hash = %s AND source_epoch = %s FOR UPDATE""",
            scope,
        ).fetchone()
        if found is None:
            raise ScopeMismatch("source scope changed during synchronization")

    def _mark(self, conn, run: UUID, state: str, code: str | None = None) -> None:
        conn.execute(
            """UPDATE matching.sync_run SET state = %s, finished_at = clock_timestamp(),
                   row_count = (SELECT count(*) FROM matching.ledger_snapshot WHERE run_id = %s),
                   validation_json = jsonb_build_object('code', %s::text)
               WHERE id = %s""",
            (state, run, code, run),
        )

    def finish_snapshot(
        self,
        run: UUID,
        result: SyncResult,
        *,
        permission_lost: bool = False,
    ) -> None:
        with self.connect() as conn:
            if permission_lost:
                conn.execute(
                    "SELECT singleton FROM matching.engine_state WHERE singleton FOR UPDATE"
                )
                conn.execute(
                    """UPDATE matching.source_state ss SET health = 'BLOCKED'
                       FROM matching.sync_run r
                       WHERE r.id = %s AND r.source = ss.source
                         AND r.scope_hash = ss.scope_hash AND r.source_epoch = ss.source_epoch""",
                    (run,),
                )
            self._mark(conn, run, result.state, result.code)

    def fail_poll(self, run: UUID, *, permission_lost: bool) -> None:
        self.finish_snapshot(
            run,
            SyncResult(SnapshotState.FAILED, "POLL_INCOMPLETE"),
            permission_lost=permission_lost,
        )

    def watermark(self, scope: Scope) -> Cursor | None:
        with self.connect() as conn:
            row = _execute_scope(
                conn,
                """SELECT watermark_ts, watermark_id FROM matching.source_state
                   WHERE source = %s AND scope_hash = %s AND source_epoch = %s""",
                scope,
            ).fetchone()
        return row if row and row[0] is not None else None

    def _tripwire(self, conn, run: UUID, scope: Scope) -> bool:
        baseline, dropped = conn.execute(
            """WITH previous AS (
                   SELECT id FROM matching.sync_run
                   WHERE source = %s AND scope_hash = %s AND source_epoch = %s
                     AND state = 'APPLIED' AND type IN ('ID_SNAPSHOT', 'CONTENT_SNAPSHOT')
                   ORDER BY snapshot_started_at DESC, id DESC LIMIT 1
               ), known AS (
                   SELECT source_ref FROM matching.ledger_snapshot
                   WHERE run_id = (SELECT id FROM previous) AND active
                   UNION
                   SELECT source_ref FROM matching.source_record
                   WHERE source = %s AND revoked_at IS NULL
               )
               SELECT count(*), count(*) FILTER (WHERE ls.source_ref IS NULL OR NOT ls.active)
               FROM known LEFT JOIN matching.ledger_snapshot ls
               ON ls.run_id = %s AND ls.source_ref = known.source_ref""",
            (scope.source, scope.fingerprint, scope.epoch, scope.source, run),
        ).fetchone()
        return mass_drop(baseline, dropped)

    def validate_and_apply(self, scope: Scope, run: UUID, count: int) -> SyncResult:
        with self.connect() as conn:
            self._lock_scope(conn, scope)
            mode, staged_count = conn.execute(
                """SELECT type, (SELECT count(*) FROM matching.ledger_snapshot WHERE run_id = %s)
                   FROM matching.sync_run
                   WHERE id = %s AND source = %s AND scope_hash = %s AND source_epoch = %s
                     AND type IN ('ID_SNAPSHOT', 'CONTENT_SNAPSHOT') AND state = 'RUNNING'
                   FOR UPDATE""",
                (run, run, scope.source, scope.fingerprint, scope.epoch),
            ).fetchone()
            issue = None
            if staged_count != count:
                issue = "COUNT_MISMATCH"
            elif self._tripwire(conn, run, scope):
                issue = "MASS_DROP"
            elif self._conflicts(conn, run, scope.source, authoritative=True):
                issue = "UNORDERED_OBSERVATIONS"
            if issue:
                result = SyncResult(SnapshotState.SUSPECT, issue)
                self._mark(conn, run, result.state, result.code)
                if issue in ("MASS_DROP", "UNORDERED_OBSERVATIONS"):
                    conn.execute(
                        """UPDATE matching.source_state SET health = 'BLOCKED' WHERE source = %s""",
                        (scope.source,),
                    )
                return result
            conn.execute(
                "UPDATE matching.sync_run SET expected_count = %s WHERE id = %s", (count, run)
            )
            self._withdraw(conn, run, scope.source, allow_missing=True)
            if mode == "CONTENT_SNAPSHOT":
                self._record_content(conn, run, scope.source, authoritative=True)
            conn.execute(
                """UPDATE matching.source_record s SET last_seen_snapshot = r.id
                   FROM matching.sync_run r JOIN matching.ledger_snapshot l ON l.run_id = r.id
                   WHERE r.id = %s AND r.source = s.source AND s.source_ref = l.source_ref
                     AND l.active AND s.revoked_at IS NULL""",
                (run,),
            )
            conn.execute(
                """UPDATE matching.source_state SET
                    last_id_snapshot_success = clock_timestamp(),
                    last_content_snapshot_success = CASE WHEN %s = 'CONTENT_SNAPSHOT'
                        THEN clock_timestamp() ELSE last_content_snapshot_success END,
                    health = CASE WHEN %s = 'CONTENT_SNAPSHOT' THEN 'HEALTHY' ELSE health END
                    WHERE source = %s""",
                (mode, mode, scope.source),
            )
            self._mark(conn, run, SnapshotState.APPLIED)
            return SyncResult(SnapshotState.APPLIED)

    def complete_poll(self, scope: Scope, run: UUID, upper: Cursor, *, trusted: bool) -> bool:
        with self.connect() as conn:
            self._lock_scope(conn, scope)
            if trusted and self._conflicts(conn, run, scope.source, authoritative=False):
                self._mark(conn, run, SnapshotState.SUSPECT, "UNORDERED_OBSERVATIONS")
                conn.execute(
                    "UPDATE matching.source_state SET health = 'BLOCKED', poll_trusted = false WHERE source = %s",
                    (scope.source,),
                )
                return False
            if trusted:
                self._withdraw(conn, run, scope.source, allow_missing=False)
                self._record_content(conn, run, scope.source, authoritative=False)
            conn.execute(
                """UPDATE matching.source_state SET watermark_ts = %s, watermark_id = %s,
                       poll_trusted = %s, last_poll_success = clock_timestamp()
                   WHERE source = %s""",
                (*upper, trusted, scope.source),
            )
            self._mark(
                conn, run, SnapshotState.APPLIED, None if trusted else "TIMESTAMPS_UNTRUSTED"
            )
            return True

    def _conflicts(self, conn, run: UUID, source: str, *, authoritative: bool) -> bool:
        return bool(
            conn.execute(
                """SELECT 1 FROM matching.ledger_snapshot l
               JOIN matching.source_record s ON s.source = %s AND s.source_ref = l.source_ref
               WHERE l.run_id = %s AND s.revoked_at IS NULL
                 AND ((l.source_sequence IS NOT NULL AND l.source_sequence = s.source_sequence)
                     OR (NOT %s AND l.source_sequence IS NULL AND s.source_sequence IS NULL
                         AND l.source_updated_at = s.source_updated_at))
                 AND (NOT l.active OR (l.content_hash IS NOT NULL AND l.content_hash <> s.current_hash))
               LIMIT 1""",
                (source, run, authoritative),
            ).fetchone()
        )

    def _withdraw(self, conn, run: UUID, source: str, *, allow_missing: bool) -> None:
        revoked = conn.execute(
            """UPDATE matching.source_record s
               SET revoked_at = clock_timestamp()
               FROM matching.sync_run r
               LEFT JOIN matching.ledger_snapshot l ON l.run_id = r.id
               WHERE r.id = %s AND s.source = %s AND s.revoked_at IS NULL
                 AND s.observed_at <= r.snapshot_started_at
                 AND l.source_ref = s.source_ref AND NOT l.active
                 AND (
                     (%s AND (s.source_sequence IS NULL OR
                         (l.source_sequence IS NOT NULL AND l.source_sequence > s.source_sequence)))
                     OR
                     (NOT %s AND (
                         (l.source_sequence IS NOT NULL AND
                             (s.source_sequence IS NULL OR l.source_sequence > s.source_sequence))
                         OR (s.source_sequence IS NULL AND l.source_updated_at >
                             coalesce(s.source_updated_at, '-infinity'))
                     ))
                 )
               RETURNING s.candidate_id""",
            (run, source, allow_missing, allow_missing),
        ).fetchall()
        if allow_missing:
            revoked.extend(
                conn.execute(
                    """UPDATE matching.source_record s SET revoked_at = clock_timestamp()
                   FROM matching.sync_run r
                   WHERE r.id = %s AND s.source = %s AND s.revoked_at IS NULL
                     AND s.observed_at <= r.snapshot_started_at
                     AND NOT EXISTS (SELECT 1 FROM matching.ledger_snapshot l
                                     WHERE l.run_id = r.id AND l.source_ref = s.source_ref)
                   RETURNING s.candidate_id""",
                    (run, source),
                ).fetchall()
            )
        conn.execute(
            """DELETE FROM matching.source_intake i USING matching.sync_run r
               WHERE r.id = %s AND i.source = %s AND i.observed_at <= r.snapshot_started_at
                 AND (EXISTS (SELECT 1 FROM matching.ledger_snapshot l
                              WHERE l.run_id = r.id AND l.source_ref = i.source_ref AND NOT l.active)
                      OR (%s AND NOT EXISTS (SELECT 1 FROM matching.ledger_snapshot l
                                             WHERE l.run_id = r.id AND l.source_ref = i.source_ref)))""",
            (run, source, allow_missing),
        )
        _invalidate_candidates(conn, {row[0] for row in revoked}, "SOURCE_WITHDRAWN")

    def _record_content(self, conn, run: UUID, source: str, *, authoritative: bool) -> None:
        updated = conn.execute(
            """WITH observed AS (
                   SELECT s.id, l.content_hash, l.source_updated_at, l.source_sequence,
                          s.current_hash IS DISTINCT FROM l.content_hash AS changed
                   FROM matching.ledger_snapshot l
                   JOIN matching.sync_run r ON r.id = l.run_id
                   JOIN matching.source_record s ON s.source = r.source AND s.source_ref = l.source_ref
                   WHERE l.run_id = %s AND s.revoked_at IS NULL AND l.active
                     AND l.content_hash IS NOT NULL AND s.observed_at <= r.snapshot_started_at
                     AND (
                         (l.source_sequence IS NOT NULL AND (
                             s.source_sequence IS NULL OR l.source_sequence > s.source_sequence))
                         OR (l.source_sequence IS NULL AND s.source_sequence IS NULL AND (
                             %s OR l.source_updated_at > coalesce(s.source_updated_at, '-infinity')))
                     )
               )
               UPDATE matching.source_record s SET current_hash = o.content_hash,
                      source_updated_at = greatest(s.source_updated_at, o.source_updated_at),
                      source_sequence = o.source_sequence,
                      observed_at = clock_timestamp(), last_seen_snapshot = %s
               FROM observed o WHERE s.id = o.id AND s.revoked_at IS NULL
               RETURNING s.candidate_id, o.changed""",
            (run, authoritative, run),
        ).fetchall()
        _invalidate_candidates(
            conn, {candidate for candidate, changed in updated if changed}, "SOURCE_CHANGED"
        )
        conn.execute(
            """INSERT INTO matching.source_intake(source, source_ref, content_hash, run_id, observed_at)
               SELECT %s, l.source_ref, l.content_hash, %s, clock_timestamp()
               FROM matching.ledger_snapshot l
               WHERE l.run_id = %s AND l.active AND l.content_hash IS NOT NULL
                 AND NOT EXISTS (SELECT 1 FROM matching.source_record s
                                 WHERE s.source = %s AND s.source_ref = l.source_ref)
               ON CONFLICT (source, source_ref) DO UPDATE SET
                   content_hash = EXCLUDED.content_hash,
                   run_id = EXCLUDED.run_id,
                   observed_at = EXCLUDED.observed_at""",
            (source, run, run, source),
        )


class PostgresRevocations:
    """A dedicated authority connection factory, separate from evaluators."""

    def __init__(self, connect):
        self.connect = connect

    @contextmanager
    def serialize(self):
        from adapters.journal import JournalError

        with self.connect() as conn:
            acquired = conn.execute(
                "SELECT pg_try_advisory_lock(hashtextextended('vc-revocation-journal', 0))",
            ).fetchone()[0]
            conn.commit()
            if not acquired:
                raise JournalError("revocation authority busy")
            try:
                yield
            finally:
                conn.execute(
                    "SELECT pg_advisory_unlock(hashtextextended('vc-revocation-journal', 0))",
                )

    def quarantine(self, *, restore: bool = False):
        from adapters.journal import JournalCheckpoint

        with self.connect() as conn:
            sequence, digest = conn.execute(
                """UPDATE matching.engine_state SET journal_healthy = false,
                       journal_enable_allowed = journal_enable_allowed AND NOT %s
                   WHERE singleton RETURNING journal_sequence, journal_digest""",
                (restore,),
            ).fetchone()
        return JournalCheckpoint(sequence, digest)

    def checkpoint(self):
        from adapters.journal import JournalCheckpoint

        with self.connect() as conn:
            sequence, digest = conn.execute(
                "SELECT journal_sequence, journal_digest FROM matching.engine_state WHERE singleton",
            ).fetchone()
        return JournalCheckpoint(sequence, digest)

    def approve_enable(self) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE matching.engine_state SET journal_enable_allowed = true WHERE singleton"
            )

    def validate_new_event(self, event) -> None:
        with self.connect() as conn:
            self._validate_event(conn, event, required_grant=True)

    def _validate_event(self, conn, event, *, required_grant: bool) -> None:
        from adapters.journal import JournalError

        seen = conn.execute(
            """SELECT journal_id, operation, effective_at, grant_ref FROM matching.revocation
               WHERE subject_hmac = %s AND identity_key_version = %s AND scope = %s
                 AND generation = %s""",
            (event.subject_hmac, event.identity_key_version, event.scope, event.generation),
        ).fetchone()
        if seen:
            if (
                str(seen[0]) != event.request_id
                or seen[1] != event.operation
                or seen[2] != datetime.fromisoformat(event.effective_at)
                or (str(seen[3]) if seen[3] else None) != event.grant_ref
            ):
                raise JournalError("revocation generation conflict")
            return
        if event.operation == "SUPERSEDE" and required_grant:
            prior = conn.execute(
                """SELECT operation, generation, effective_at FROM matching.revocation
                   WHERE subject_hmac = %s AND identity_key_version = %s AND scope = %s
                   ORDER BY generation DESC LIMIT 1""",
                (event.subject_hmac, event.identity_key_version, event.scope),
            ).fetchone()
            if prior is None or prior[0] != "REVOKE" or prior[1] >= event.generation:
                raise JournalError("supersession requires a newer generation")
            approved = conn.execute(
                """SELECT 1 FROM matching.processing_grant g
                   JOIN matching.source_record s ON s.id = g.source_record_id
                   WHERE g.id = %s AND s.subject_hmac = %s AND s.identity_key_version = %s
                     AND (%s = 'subject' OR %s = 'source:' || s.source)
                     AND s.revoked_at IS NULL AND g.purpose = 'talent_matching'
                     AND g.revoked_at IS NULL AND g.valid_from > %s
                     AND g.valid_from <= clock_timestamp()
                     AND g.valid_to > clock_timestamp() AND g.retention_until > clock_timestamp()""",
                (
                    event.grant_ref,
                    event.subject_hmac,
                    event.identity_key_version,
                    event.scope,
                    event.scope,
                    prior[2],
                ),
            ).fetchone()
            if not approved:
                raise JournalError("supersession grant not verified")

    def apply(self, frames, *, enable: bool) -> None:
        from adapters.journal import JournalCheckpoint, verify_checkpoint

        with self.connect() as conn:
            sequence, digest = conn.execute(
                """SELECT journal_sequence, journal_digest
                   FROM matching.engine_state WHERE singleton FOR UPDATE""",
            ).fetchone()
            checkpoint = JournalCheckpoint(sequence, digest)
            verify_checkpoint(frames, checkpoint)
            # Lock the union once in candidate ID order, before changing source/grant rows.
            pending = frames[sequence:]
            subjects = sorted({frame.event.subject_hmac for frame in pending})
            if subjects:
                conn.execute(
                    """SELECT c.id FROM matching.candidate_ref c
                       WHERE EXISTS (SELECT 1 FROM matching.source_record s
                                     WHERE s.candidate_id = c.id AND s.subject_hmac = ANY(%s))
                       ORDER BY c.id FOR UPDATE""",
                    (subjects,),
                ).fetchall()
            for frame in pending:
                self._apply_event(conn, frame.event)
                checkpoint = frame.checkpoint
            conn.execute(
                """UPDATE matching.engine_state
                   SET journal_sequence = %s, journal_digest = %s,
                       journal_healthy = %s AND journal_enable_allowed,
                       journal_verified_at = clock_timestamp()
                   WHERE singleton""",
                (checkpoint.sequence, checkpoint.digest, enable),
            )

    def _apply_event(self, conn, event) -> None:
        # The journal is authenticated. A restored database may predate the new
        # grant, so historical supersessions do not synthesize or restore grants.
        self._validate_event(conn, event, required_grant=False)
        inserted = conn.execute(
            """INSERT INTO matching.revocation
               (journal_id, subject_hmac, identity_key_version, scope, generation,
                effective_at, operation, grant_ref)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
               ON CONFLICT (journal_id) DO NOTHING RETURNING journal_id""",
            (
                event.request_id,
                event.subject_hmac,
                event.identity_key_version,
                event.scope,
                event.generation,
                event.effective_at,
                event.operation,
                event.grant_ref,
            ),
        ).fetchone()
        if not inserted or event.operation != "REVOKE":
            return
        newer = conn.execute(
            """SELECT 1 FROM matching.revocation
               WHERE subject_hmac = %s AND identity_key_version = %s AND scope = %s
                 AND generation > %s AND effective_at <= clock_timestamp() LIMIT 1""",
            (event.subject_hmac, event.identity_key_version, event.scope, event.generation),
        ).fetchone()
        if newer:
            return
        affected = conn.execute(
            """WITH scoped AS (
                   SELECT s.id, s.candidate_id
                   FROM matching.source_record s
                   WHERE s.subject_hmac = %s AND s.identity_key_version = %s
                     AND (%s = 'subject' OR %s = 'source:' || s.source)
               ), blocked AS (
                   UPDATE matching.processing_grant g SET revoked_at = %s::timestamptz
                   FROM scoped s WHERE g.source_record_id = s.id AND g.revoked_at IS NULL
                     AND g.valid_from <= %s::timestamptz
               )
               SELECT DISTINCT candidate_id FROM scoped""",
            (
                event.subject_hmac,
                event.identity_key_version,
                event.scope,
                event.scope,
                event.effective_at,
                event.effective_at,
            ),
        ).fetchall()
        _invalidate_candidates(conn, {row[0] for row in affected}, "DIRECT_REVOKE")
        conn.execute(
            """INSERT INTO matching.revocation_event(journal_id)
               VALUES (%s) ON CONFLICT DO NOTHING""",
            (event.request_id,),
        )
