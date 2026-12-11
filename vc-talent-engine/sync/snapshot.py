"""Contracts for authoritative, scope-bound source snapshots."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol
from uuid import UUID


class SnapshotKind(StrEnum):
    IDS = "IDS"
    CONTENT = "CONTENT"


class SnapshotState(StrEnum):
    FAILED = "FAILED"
    SUSPECT = "SUSPECT"
    APPLIED = "APPLIED"


class SourceError(Exception):
    """A source operation failed without proving permission loss."""


class PermissionLost(SourceError):
    """A source reported an explicit permission failure."""


class InvalidSnapshot(SourceError):
    """Snapshot provenance or pagination was invalid."""


@dataclass(frozen=True)
class Scope:
    source: str
    fingerprint: str
    epoch: int


@dataclass(frozen=True)
class Observation:
    source_ref: str
    updated_at: datetime
    active: bool
    content_hash: str | None = None
    sequence: int | None = None

    @property
    def cursor(self) -> tuple[datetime, str]:
        return self.updated_at, self.source_ref

    def validate(self, *, content_required: bool) -> None:
        if (
            not self.source_ref
            or "\x00" in self.source_ref
            or len(self.source_ref) > 512
            or self.updated_at.utcoffset() is None
            or type(self.active) is not bool
            or (self.sequence is not None and self.sequence < 0)
        ):
            raise InvalidSnapshot("INVALID_OBSERVATION")
        if self.content_hash is not None and (
            len(self.content_hash) != 64
            or any(char not in "0123456789abcdef" for char in self.content_hash)
        ):
            raise InvalidSnapshot("INVALID_CONTENT_HASH")
        if content_required and self.active and self.content_hash is None:
            raise InvalidSnapshot("MISSING_CONTENT_HASH")


@dataclass(frozen=True)
class Page:
    rows: tuple[Observation, ...]
    end: bool


@dataclass(frozen=True)
class Snapshot:
    scope: Scope
    authoritative: bool
    expected_count: int | None
    pages: Iterable[Page]


@dataclass(frozen=True)
class SyncResult:
    state: SnapshotState
    code: str | None = None


class SnapshotRepository(Protocol):
    def serialize(self, scope: Scope): ...
    def begin_snapshot(self, scope: Scope, kind: SnapshotKind) -> UUID: ...
    def add_snapshot_page(self, run: UUID, rows: tuple[Observation, ...]) -> None: ...
    def validate_and_apply(self, scope: Scope, run: UUID, count: int) -> SyncResult: ...
    def finish_snapshot(
        self, run: UUID, result: SyncResult, *, permission_lost: bool = False
    ) -> None: ...


def checked_pages(
    pages: Iterable[Page],
    *,
    max_page_rows: int = 1000,
) -> Iterator[Page]:
    """Check the explicit terminal marker before any caller publishes state."""
    ended = False
    for page in pages:
        if ended or len(page.rows) > max_page_rows or (not page.rows and not page.end):
            raise InvalidSnapshot("INVALID_PAGE")
        ended = page.end
        yield page
    if not ended:
        raise InvalidSnapshot("MISSING_END_OF_STREAM")


def mass_drop(previous_count: int, missing_count: int) -> bool:
    """Apply the configured initial tripwire without floating rounding."""
    return missing_count > 100 or (previous_count > 0 and missing_count * 20 > previous_count)
