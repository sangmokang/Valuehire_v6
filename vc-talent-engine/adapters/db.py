"""Connection guard for the synthetic command line and integration tests."""

import os
from pathlib import Path

import psycopg
from psycopg.conninfo import conninfo_to_dict


def synthetic_connection(dsn: str, **kwargs) -> psycopg.Connection:
    options = conninfo_to_dict(dsn)
    socket_dir = Path(options.get("host", "")).expanduser()
    if (
        not socket_dir.is_absolute()
        or not socket_dir.is_dir()
        or not options.get("dbname", "").startswith("vc_talent_synthetic")
        or "," in str(socket_dir)
        or not options.keys() <= {"host", "dbname", "port", "user", "password"}
        or any(os.environ.get(name) for name in ("PGHOSTADDR", "PGSERVICE", "PGOPTIONS"))
        or not {"host", "dbname", "port", "user"} <= options.keys()
        or not options["port"].isdigit()
    ):
        raise ValueError("ISOLATED_SYNTHETIC_DATABASE_REQUIRED")
    # A concrete Unix socket host plus these explicit libpq options override ambient defaults.
    return psycopg.connect(dsn, connect_timeout=3, **kwargs)
