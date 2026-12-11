"""Stage and validate source pages before an eligible snapshot may change authority."""

from contextlib import AbstractContextManager
from typing import Protocol

from sync.snapshot import (
    InvalidSnapshot,
    PermissionLost,
    Scope,
    Snapshot,
    SnapshotKind,
    SnapshotRepository,
    SnapshotState,
    SourceError,
    SyncResult,
    checked_pages,
)


class SnapshotSource(Protocol):
    def open_snapshot(
        self,
        scope: Scope,
        kind: SnapshotKind,
    ) -> AbstractContextManager[Snapshot]: ...


def reconcile(
    repository: SnapshotRepository,
    source: SnapshotSource,
    scope: Scope,
    kind: SnapshotKind,
) -> SyncResult:
    with repository.serialize(scope):
        run = repository.begin_snapshot(scope, kind)
        count = 0
        previous_ref = ""
        try:
            with source.open_snapshot(scope, kind) as snapshot:
                if snapshot.scope != scope:
                    raise PermissionLost("SCOPE_CHANGED")
                if not snapshot.authoritative or snapshot.expected_count is None:
                    result = SyncResult(SnapshotState.SUSPECT, "NONAUTHORITATIVE")
                    repository.finish_snapshot(run, result)
                    return result
                if snapshot.expected_count < 0:
                    raise InvalidSnapshot("INVALID_EXPECTED_COUNT")
                for page in checked_pages(snapshot.pages):
                    for row in page.rows:
                        row.validate(content_required=kind is SnapshotKind.CONTENT)
                        if row.source_ref <= previous_ref:
                            raise InvalidSnapshot("NONMONOTONE_ID")
                        previous_ref = row.source_ref
                    count += len(page.rows)
                    if count > snapshot.expected_count:
                        raise InvalidSnapshot("COUNT_MISMATCH")
                    repository.add_snapshot_page(run, page.rows)
                if count != snapshot.expected_count:
                    raise InvalidSnapshot("COUNT_MISMATCH")
        except PermissionLost:
            result = SyncResult(SnapshotState.FAILED, "SOURCE_PERMISSION_LOST")
            repository.finish_snapshot(run, result, permission_lost=True)
            return result
        except (SourceError, TimeoutError):
            result = SyncResult(SnapshotState.FAILED, "SNAPSHOT_INCOMPLETE")
            repository.finish_snapshot(run, result)
            return result
        return repository.validate_and_apply(scope, run, count)
