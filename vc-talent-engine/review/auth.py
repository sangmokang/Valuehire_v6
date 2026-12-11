"""In-memory reviewer sessions for the loopback synthetic server."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic
from uuid import UUID

SESSION_TTL = 30 * 60


@dataclass(frozen=True)
class Session:
    reviewer_id: UUID
    csrf: str
    expires_at: float


class Sessions:
    def __init__(
        self,
        credentials: Mapping[UUID, str],
        *,
        clock: Callable[[], float] = monotonic,
    ):
        if not credentials or len(credentials) > 100:
            raise ValueError("review credentials required")
        if any(
            len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest)
            for digest in credentials.values()
        ):
            raise ValueError("uppercase or invalid credential digest")
        if len(set(credentials.values())) != len(credentials):
            raise ValueError("each reviewer must use a separate credential")
        self._credentials = {digest: reviewer for reviewer, digest in credentials.items()}
        self._clock = clock
        self._sessions: dict[str, Session] = {}
        self._failures: list[float] = []
        self._lock = Lock()

    def login(self, credential: str) -> tuple[str, Session] | None:
        now = self._clock()
        with self._lock:
            self._failures = [failure for failure in self._failures if failure > now - 60]
            if len(self._failures) >= 10:
                return None
            reviewer = (
                self._credentials.get(self._digest(credential))
                if 32 <= len(credential) <= 128
                else None
            )
            if reviewer is None:
                self._failures.append(now)
                return None
            self._sessions = {
                token: session
                for token, session in self._sessions.items()
                if session.expires_at > now
            }
            if len(self._sessions) >= 100:
                return None
            token = token_urlsafe(32)
            session = Session(reviewer, token_urlsafe(32), now + SESSION_TTL)
            self._sessions[self._digest(token)] = session
            return token, session

    def get(self, token: str | None) -> Session | None:
        if token is None or len(token) != 43:
            return None
        with self._lock:
            digest = self._digest(token)
            session = self._sessions.get(digest)
            if session is not None and session.expires_at <= self._clock():
                del self._sessions[digest]
                return None
            return session

    def logout(self, token: str) -> None:
        with self._lock:
            self._sessions.pop(self._digest(token), None)

    @staticmethod
    def valid_csrf(session: Session, supplied: str) -> bool:
        return supplied.isascii() and compare_digest(session.csrf, supplied)

    @staticmethod
    def _digest(token: str) -> str:
        return sha256(token.encode()).hexdigest()
