"""Source-record authorization for the parser boundary."""

from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class ProcessingGrant:
    source_record_id: str
    purpose: str
    allowed_operations: frozenset[str]
    legal_basis_ref: str
    verified_by: str
    valid_from: datetime
    valid_to: datetime
    retention_until: datetime
    version: int
    revoked_at: datetime | None = None


def require_grant(
    grant: ProcessingGrant | None,
    *,
    source_record_id: str,
    purpose: str,
    operation: str,
    now: datetime,
) -> None:
    if grant is None or any(
        instant.utcoffset() is None
        for instant in (now, grant.valid_from, grant.valid_to, grant.retention_until)
    ):
        raise PermissionError("GRANT_REQUIRED")

    if not (
        source_record_id
        and grant.source_record_id == source_record_id
        and purpose
        and grant.purpose == purpose
        and operation in grant.allowed_operations
        and grant.legal_basis_ref.strip()
        and grant.verified_by.strip()
        and grant.version > 0
        and grant.revoked_at is None
        and grant.valid_from <= now < min(grant.valid_to, grant.retention_until)
    ):
        raise PermissionError("GRANT_REQUIRED")
