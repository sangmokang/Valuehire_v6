"""Overlapping, fixed-upper-bound polling. Every staged page is replay-safe."""

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Protocol
from uuid import UUID

from sync.snapshot import (
    InvalidSnapshot,
    Observation,
    Page,
    PermissionLost,
    Scope,
    SourceError,
    checked_pages,
)

Cursor = tuple[datetime, str]


@dataclass(frozen=True)
class Poll:
    scope: Scope
    upper_time: datetime
    timestamp_trusted: bool
    pages: Iterable[Page]


class PollSource(Protocol):
    def open_poll(self, scope: Scope, since: datetime | None) -> AbstractContextManager[Poll]: ...


class PollRepository(Protocol):
    def serialize(self, scope: Scope): ...
    def watermark(self, scope: Scope) -> Cursor | None: ...
    def begin_poll(self, scope: Scope) -> UUID: ...
    def add_poll_page(self, run: UUID, rows: tuple[Observation, ...]) -> None: ...
    def complete_poll(self, scope: Scope, run: UUID, upper: Cursor, *, trusted: bool) -> bool: ...
    def fail_poll(self, run: UUID, *, permission_lost: bool) -> None: ...


def poll_once(
    repository: PollRepository,
    source: PollSource,
    scope: Scope,
    *,
    overlap: timedelta = timedelta(minutes=10),
) -> bool:
    if overlap <= timedelta(0):
        raise ValueError("poll overlap must be positive")
    with repository.serialize(scope):
        watermark = repository.watermark(scope)
        since = watermark[0] - overlap if watermark else None
        run = repository.begin_poll(scope)
        cursor = None
        try:
            with source.open_poll(scope, since) as poll:
                if poll.scope != scope:
                    raise PermissionLost("SCOPE_CHANGED")
                upper = poll.upper_time
                trusted = poll.timestamp_trusted
                if upper.utcoffset() is None or (watermark and upper < watermark[0]):
                    raise InvalidSnapshot("INVALID_POLL_UPPER_BOUND")
                for page in checked_pages(poll.pages):
                    for row in page.rows:
                        row.validate(content_required=True)
                        if (
                            row.updated_at > upper
                            or (since is not None and row.updated_at < since)
                            or (cursor is not None and row.cursor <= cursor)
                        ):
                            raise InvalidSnapshot("INVALID_POLL_CURSOR")
                        cursor = row.cursor
                    repository.add_poll_page(run, page.rows)
        except PermissionLost:
            repository.fail_poll(run, permission_lost=True)
            return False
        except (SourceError, TimeoutError):
            repository.fail_poll(run, permission_lost=False)
            return False
        # The source clock progresses even when no rows have changed. The next
        # poll includes the overlap around this boundary and repeats equal IDs.
        upper_cursor = (upper, cursor[1] if cursor and cursor[0] == upper else "")
        return repository.complete_poll(scope, run, upper_cursor, trusted=trusted)
