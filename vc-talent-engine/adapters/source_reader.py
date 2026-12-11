"""Read metadata from an explicitly approved PostgreSQL source view."""

from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from time import monotonic

import psycopg
from psycopg import sql

from sync.poller import Poll
from sync.snapshot import (
    InvalidSnapshot,
    Observation,
    Page,
    PermissionLost,
    Scope,
    Snapshot,
    SnapshotKind,
    SourceError,
)


@dataclass(frozen=True)
class PostgreSQLSourceReader:
    connect: Callable[[], psycopg.Connection]
    scope: Scope
    view_schema: str
    view_name: str
    expected_role: str
    authoritative: bool = False
    timestamp_trusted: bool = False
    page_size: int = 500

    def __post_init__(self):
        if not 1 <= self.page_size <= 1000 or not self.expected_role:
            raise ValueError("INVALID_SOURCE_READER_CONFIG")

    @property
    def _view(self):
        return sql.Identifier(self.view_schema, self.view_name)

    @contextmanager
    def _transaction(self, scope: Scope):
        if scope != self.scope:
            raise PermissionLost("SCOPE_MISMATCH")
        try:
            with self.connect() as connection, connection.transaction():
                connection.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                connection.execute("SET LOCAL statement_timeout TO '15s'")
                connection.execute("SET LOCAL idle_in_transaction_session_timeout TO '15s'")
                role = connection.execute(
                    """
                    SELECT rolname, rolsuper, rolbypassrls
                    FROM pg_catalog.pg_roles WHERE rolname = current_user
                    """
                ).fetchone()
                if role != (self.expected_role, False, False):
                    raise PermissionLost("UNAPPROVED_SOURCE_ROLE")
                yield connection
        except psycopg.errors.InsufficientPrivilege:
            raise PermissionLost("SOURCE_PERMISSION_LOST") from None
        except psycopg.Error:
            raise SourceError("SOURCE_READ_FAILED") from None

    @contextmanager
    def open_snapshot(self, scope: Scope, kind: SnapshotKind):
        deadline = monotonic() + 60
        with self._transaction(scope) as connection:
            count = connection.execute(
                sql.SQL("SELECT count(*) FROM {}").format(self._view)
            ).fetchone()[0]
            content = sql.SQL("content_hash") if kind == SnapshotKind.CONTENT else sql.SQL("NULL")
            query = sql.SQL(
                "SELECT stable_id, updated_at, active, {}, observation_sequence FROM {} "
                'WHERE (%s::text IS NULL OR stable_id COLLATE "C" > %s) '
                'ORDER BY stable_id COLLATE "C" LIMIT %s'
            ).format(content, self._view)
            pages = self._pages(
                connection,
                query,
                lambda last: (last, last),
                lambda row: row[0],
                deadline,
            )
            yield Snapshot(scope, self.authoritative, count, pages)

    @contextmanager
    def open_poll(self, scope: Scope, since):
        deadline = monotonic() + 60
        with self._transaction(scope) as connection:
            upper = connection.execute("SELECT statement_timestamp()").fetchone()[0]
            query = sql.SQL(
                "SELECT stable_id, updated_at, active, content_hash, observation_sequence FROM {} "
                "WHERE updated_at <= %s AND (%s::timestamptz IS NULL OR updated_at >= %s) "
                'AND (%s::timestamptz IS NULL OR (updated_at, stable_id COLLATE "C") > (%s, %s)) '
                'ORDER BY updated_at, stable_id COLLATE "C" LIMIT %s'
            ).format(self._view)

            def bounds(last):
                timestamp, stable_id = last if last is not None else (None, None)
                return upper, since, since, timestamp, timestamp, stable_id

            yield Poll(
                scope,
                upper,
                self.timestamp_trusted,
                self._pages(
                    connection,
                    query,
                    bounds,
                    lambda row: (row[1], row[0]),
                    deadline,
                ),
            )

    def _pages(self, connection, query, bounds, sort_key, deadline):
        last = None
        while monotonic() < deadline:
            rows = connection.execute(query, (*bounds(last), self.page_size + 1)).fetchall()
            keys = [sort_key(row) for row in rows]
            if len(set(keys)) != len(keys):
                raise InvalidSnapshot("DUPLICATE_SOURCE_CURSOR")
            page = rows[: self.page_size]
            end = len(rows) <= self.page_size
            yield Page(tuple(Observation(*row) for row in page), end=end)
            if end:
                return
            last = keys[self.page_size - 1]
        raise SourceError("SOURCE_DEADLINE")
