import os
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from adapters.db import synthetic_connection
from adapters.source_reader import PostgreSQLSourceReader
from sync.snapshot import PermissionLost, Scope, SnapshotKind


def test_source_view_is_repeatable_keyset_and_read_only():
    dsn = os.environ.get("VC_TALENT_SOURCE_READER_TEST_DSN")
    if not dsn:
        pytest.skip("requires a dedicated local synthetic DB")
    schema = "source_fixture_" + uuid4().hex
    role = "reader_fixture_" + uuid4().hex
    with synthetic_connection(dsn) as owner:
        owner.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(schema)))
        owner.execute(sql.SQL("CREATE ROLE {} NOLOGIN").format(sql.Identifier(role)))
        owner.execute(
            sql.SQL(
                "CREATE TABLE {} (stable_id text PRIMARY KEY, updated_at timestamptz, active boolean, "
                "content_hash text, observation_sequence bigint)"
            ).format(sql.Identifier(schema, "metadata"))
        )
        owner.execute(
            sql.SQL(
                "INSERT INTO {} SELECT i::text,statement_timestamp(),true,repeat('a',64),i "
                "FROM generate_series(1,5) i"
            ).format(sql.Identifier(schema, "metadata"))
        )
        owner.execute(
            sql.SQL("CREATE VIEW {} AS SELECT * FROM {}").format(
                sql.Identifier(schema, "approved"),
                sql.Identifier(schema, "metadata"),
            )
        )
        owner.execute(
            sql.SQL("GRANT USAGE ON SCHEMA {} TO {}").format(
                sql.Identifier(schema),
                sql.Identifier(role),
            )
        )
        owner.execute(
            sql.SQL("GRANT SELECT ON {} TO {}").format(
                sql.Identifier(schema, "approved"),
                sql.Identifier(role),
            )
        )

    def connect():
        connection = synthetic_connection(dsn)
        connection.execute(sql.SQL("SET ROLE {}").format(sql.Identifier(role)))
        connection.commit()
        return connection

    try:
        scope = Scope("fixture", "fixture-scope", 1)
        reader = PostgreSQLSourceReader(
            connect,
            scope,
            schema,
            "approved",
            role,
            authoritative=True,
            page_size=2,
        )
        with reader.open_snapshot(scope, SnapshotKind.CONTENT) as snapshot:
            assert snapshot.authoritative and snapshot.expected_count == 5
            pages = iter(snapshot.pages)
            assert [item.source_ref for item in next(pages).rows] == ["1", "2"]
            with synthetic_connection(dsn) as owner:
                owner.execute(
                    sql.SQL("DELETE FROM {} WHERE stable_id = '3'").format(
                        sql.Identifier(schema, "metadata")
                    )
                )
            assert [item.source_ref for page in pages for item in page.rows] == ["3", "4", "5"]
        with reader.open_poll(scope, None) as poll:
            assert [item.source_ref for page in poll.pages for item in page.rows] == [
                "1",
                "2",
                "4",
                "5",
            ]
        with connect() as source, pytest.raises(psycopg.errors.InsufficientPrivilege):
            source.execute(sql.SQL("DELETE FROM {}").format(sql.Identifier(schema, "approved")))
        with synthetic_connection(dsn) as owner:
            owner.execute(
                sql.SQL("REVOKE SELECT ON {} FROM {}").format(
                    sql.Identifier(schema, "approved"),
                    sql.Identifier(role),
                )
            )
        with (
            pytest.raises(PermissionLost, match="SOURCE_PERMISSION_LOST"),
            reader.open_snapshot(scope, SnapshotKind.IDS),
        ):
            pytest.fail("revoked source was readable")
    finally:
        with synthetic_connection(dsn) as owner:
            owner.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(schema)))
            owner.execute(sql.SQL("DROP ROLE {}").format(sql.Identifier(role)))
