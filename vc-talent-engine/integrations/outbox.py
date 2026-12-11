"""Fenced local outbox dispatcher, with delivery disabled by default."""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol
from uuid import UUID

from psycopg import Connection


class Delivery(StrEnum):
    DELIVERED = "DELIVERED"
    DELIVERY_UNKNOWN = "DELIVERY_UNKNOWN"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class Notice:
    """The only fields the delivery adapter can receive."""

    event_id: UUID
    result_id: UUID | None
    run_id: UUID | None


@dataclass(frozen=True)
class Claim:
    notice: Notice
    token: UUID


class DeliveryStore(Protocol):
    def claim(self) -> Claim | None: ...
    def begin(self, claim: Claim) -> bool: ...
    def finish(self, claim: Claim, state: Delivery) -> bool: ...
    def sweep(self) -> int: ...


class OutboxStore:
    def __init__(
        self, connect: Callable[[], AbstractContextManager[Connection]], lease_seconds: int = 30
    ):
        if not 5 <= lease_seconds <= 120:
            raise ValueError("lease must be between 5 and 120 seconds")
        self._connect = connect
        self._lease_seconds = lease_seconds

    def claim(self) -> Claim | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT event_id, result_id, run_id, token FROM matching.claim_notice(%s)",
                (self._lease_seconds,),
            ).fetchone()
            if row:
                return Claim(Notice(row[0], row[1], row[2]), row[3])
            return None

    def begin(self, claim: Claim) -> bool:
        with self._connect() as connection:
            return connection.execute(
                "SELECT matching.begin_notice(%s, %s)",
                (claim.notice.event_id, claim.token),
            ).fetchone()[0]

    def finish(self, claim: Claim, state: Delivery) -> bool:
        with self._connect() as connection:
            return connection.execute(
                "SELECT matching.finish_notice(%s, %s, %s)",
                (claim.notice.event_id, claim.token, state.value),
            ).fetchone()[0]

    def sweep(self) -> int:
        with self._connect() as connection:
            return connection.execute("SELECT matching.sweep_notices()").fetchone()[0]


def dispatch_once(
    store: DeliveryStore,
    send: Callable[[Notice], None],
    *,
    enabled: bool = False,
) -> Delivery | None:
    """An uncertain side effect is terminal until manually reconciled."""
    if not enabled:
        return None

    store.sweep()
    claim = store.claim()
    if claim is None:
        return None
    if not store.begin(claim):
        return Delivery.CANCELLED

    # The adapter must impose a bounded deadline and confirm acknowledgement
    # before returning. Any exception may arrive after the destination accepted
    # the notice, so the claimed delivery is never retried automatically.
    try:
        send(claim.notice)
    except Exception:  # noqa: BLE001 - any adapter error could follow a successful send
        state = Delivery.DELIVERY_UNKNOWN
    else:
        state = Delivery.DELIVERED
    return state if store.finish(claim, state) else Delivery.DELIVERY_UNKNOWN
