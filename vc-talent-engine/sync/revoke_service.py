"""Durable journal first, transactional eligibility blocking, then acknowledgement."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

from psycopg import Error

from adapters.journal import (
    FileJournal,
    JournalCheckpoint,
    JournalError,
    JournalEvent,
    JournalFrame,
    verify_checkpoint,
)


class PendingRevocation(Exception):
    """Acknowledgement is withheld until journal and database agree."""


class RevocationRepository(Protocol):
    def serialize(self) -> AbstractContextManager: ...
    def quarantine(self, *, restore: bool = False) -> JournalCheckpoint: ...
    def checkpoint(self) -> JournalCheckpoint: ...
    def validate_new_event(self, event: JournalEvent) -> None: ...
    def apply(self, frames: tuple[JournalFrame, ...], *, enable: bool) -> None: ...
    def approve_enable(self) -> None: ...


@dataclass(frozen=True)
class RevocationReceipt:
    request_id: str
    journal_sequence: int


class RevocationService:
    def __init__(
        self,
        repository: RevocationRepository,
        journal: FileJournal,
        *,
        authorize: Callable[[str, JournalEvent], bool],
        identity_key_versions: frozenset[str],
    ):
        self.repository = repository
        self.journal = journal
        self.authorize = authorize
        self.identity_key_versions = identity_key_versions

    def _verify_identities(self, frames: tuple[JournalFrame, ...]) -> None:
        if any(
            frame.event.identity_key_version not in self.identity_key_versions for frame in frames
        ):
            raise JournalError("historical identity key unavailable")

    def submit(self, actor: str, event: JournalEvent) -> RevocationReceipt:
        event.validate()
        if (
            not self.authorize(actor, event)
            or event.identity_key_version not in self.identity_key_versions
            or datetime.fromisoformat(event.effective_at) > datetime.now(UTC)
        ):
            raise PermissionError("revocation request not verified")
        try:
            with self.repository.serialize():
                self.repository.validate_new_event(event)
                required = self.repository.quarantine()
                frames = self.journal.append(event, required=required)
                self._verify_identities(frames)
                self.repository.apply(frames, enable=True)
        except (JournalError, Error) as error:
            raise PendingRevocation("revocation authority has not acknowledged request") from error
        receipt = next(
            frame.checkpoint for frame in frames if frame.event.request_id == event.request_id
        )
        return RevocationReceipt(event.request_id, receipt.sequence)

    def watch(self) -> JournalCheckpoint:
        """Verify journal continuity and apply a pending durable write after failure."""
        with self.repository.serialize():
            required = self.repository.checkpoint()
            try:
                frames = self.journal.read(required=required)
                self._verify_identities(frames)
            except JournalError:
                self.repository.quarantine()
                raise
            self.repository.apply(frames, enable=True)
            return frames[-1].checkpoint if frames else required

    def replay_restore(self, trusted_checkpoint: JournalCheckpoint) -> None:
        """Restore remains quarantined pending reconciliation and operator sign-off."""
        with self.repository.serialize():
            required = self.repository.quarantine(restore=True)
            frames = self.journal.read(required=required)
            self._verify_identities(frames)
            verify_checkpoint(frames, trusted_checkpoint)
            self.repository.apply(frames, enable=False)

    def resume_after_restore(
        self, trusted_checkpoint: JournalCheckpoint, *, approved: bool
    ) -> None:
        if not approved:
            raise PermissionError("restoration sign-off required")
        with self.repository.serialize():
            required = self.repository.quarantine(restore=True)
            frames = self.journal.read(required=required)
            self._verify_identities(frames)
            verify_checkpoint(frames, trusted_checkpoint)
            actual = frames[-1].checkpoint if frames else JournalCheckpoint()
            if required != actual:
                raise JournalError("restoration must replay the current checkpoint before sign-off")
            self.repository.approve_enable()
            self.repository.apply(frames, enable=True)
