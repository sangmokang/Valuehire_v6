"""Apply the bundled migrations to an isolated synthetic PostgreSQL database."""

import os
from hashlib import sha256
from pathlib import Path

from adapters.db import synthetic_connection

MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def apply(dsn: str) -> list[str]:
    applied = []
    with synthetic_connection(dsn, autocommit=True) as conn:
        for migration in sorted(MIGRATIONS.glob("*.sql")):
            source = migration.read_bytes()
            digest = sha256(source).hexdigest()
            begin, _, remainder = source.decode().strip().partition("\n")
            body, _, commit = remainder.rpartition("\n")
            if begin != "BEGIN;" or commit != "COMMIT;":
                raise ValueError(f"INVALID_MIGRATION_TRANSACTION: {migration.name}")

            with conn.transaction():
                conn.execute("SELECT pg_advisory_xact_lock(130712, 1)")
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS public.vc_talent_synthetic_migration (
                        name text PRIMARY KEY,
                        content_digest text NOT NULL,
                        applied_at timestamptz NOT NULL DEFAULT clock_timestamp()
                    )
                    """)
                conn.execute("REVOKE ALL ON public.vc_talent_synthetic_migration FROM PUBLIC")
                existing = conn.execute(
                    "SELECT content_digest FROM public.vc_talent_synthetic_migration WHERE name=%s",
                    (migration.name,),
                ).fetchone()
                if existing is not None:
                    if existing[0] != digest:
                        raise ValueError(f"MIGRATION_DIGEST_CHANGED: {migration.name}")
                    continue
                conn.execute(body)
                conn.execute(
                    "INSERT INTO public.vc_talent_synthetic_migration (name,content_digest) "
                    "VALUES (%s,%s)",
                    (migration.name, digest),
                )
                applied.append(migration.name)
    return applied


if __name__ == "__main__":
    names = apply(os.environ["VC_TALENT_TEST_DSN"])
    print("\n".join(names) if names else "Synthetic schema is current.")
