"""Staging-only checks for source authorization around the actual parser."""

import os
from hashlib import sha256

import pytest
from psycopg.conninfo import conninfo_to_dict

from adapters.db import synthetic_connection
from ingestion import persist
from ingestion.parser import ParseError, RecordMapping

BYTES = b'{"id":"synthetic-profile","summary":"Experience\\nName: Synthetic Example\\nProduction Kubernetes monitoring"}'
MAPPING = RecordMapping("id", "synthetic-profile", ("summary",))


@pytest.fixture
def scenario(tmp_path):
    dsn = os.getenv("VC_TALENT_INGEST_TEST_DSN")
    if not dsn:
        pytest.skip("requires separately migrated vc_talent_synthetic_ingest_test database")
    assert conninfo_to_dict(dsn).get("dbname") == "vc_talent_synthetic_ingest_test"
    path = tmp_path / "synthetic.json"
    path.write_bytes(BYTES)
    digest = sha256(BYTES).hexdigest()

    with synthetic_connection(dsn) as conn:
        release, source = conn.execute("SELECT gen_random_uuid(), gen_random_uuid()").fetchone()
        conn.execute(
            """INSERT INTO matching.engine_release(id,manifest_digest,manifest,state,approved_at)
               VALUES (%s,%s,'{}','APPROVED',clock_timestamp())""",
            (release, release.hex * 2),
        )
        conn.execute(
            """UPDATE matching.engine_state
               SET active_release_id=%s,journal_healthy=true,journal_verified_at=clock_timestamp()""",
            (release,),
        )
        conn.execute(
            """INSERT INTO matching.source_state
                 (source,scope_hash,health,last_id_snapshot_success,last_content_snapshot_success)
               VALUES (%s,'synthetic','HEALTHY',clock_timestamp(),clock_timestamp())""",
            (str(source),),
        )
        candidate = conn.execute(
            """INSERT INTO matching.candidate_ref(active,processing_allowed,processing_expires_at)
               VALUES (true,true,clock_timestamp() + interval '1 day') RETURNING id"""
        ).fetchone()[0]
        source_record = conn.execute(
            """INSERT INTO matching.source_record(source,source_ref,subject_hmac,candidate_id,current_hash)
               VALUES (%s,'synthetic-profile',%s,%s,%s) RETURNING id""",
            (str(source), source.hex * 2, candidate, digest),
        ).fetchone()[0]
        grant = conn.execute(
            """INSERT INTO matching.processing_grant
                 (source_record_id,purpose,allowed_ops,legal_basis_ref,verified_by,
                  valid_from,valid_to,retention_until,version)
               VALUES (%s,'talent_matching','{parse,search,evaluate}','synthetic','fixture',
                       clock_timestamp() - interval '1 hour',clock_timestamp() + interval '1 day',
                       clock_timestamp() + interval '1 day',1) RETURNING id""",
            (source_record,),
        ).fetchone()[0]
    return dsn, path, candidate, source_record, grant


def _ingest(scenario):
    dsn, path, _, source_record, grant = scenario
    return persist.ingest_synthetic_document(
        dsn,
        path,
        source_record_id=source_record,
        grant_id=grant,
        mapping=MAPPING,
        detailed=True,
    )


def test_ingestion_transaction_stores_redacted_evidence_once(scenario):
    first = _ingest(scenario)
    assert _ingest(scenario) == first
    dsn, _, candidate, source_record, grant_id = scenario
    with synthetic_connection(dsn) as conn:
        assert conn.execute(
            "SELECT generation,current_profile_version_id FROM matching.candidate_ref WHERE id=%s",
            (candidate,),
        ).fetchone() == (2, first)
        assert conn.execute(
            """SELECT source_record_id,grant_id,source_content_hash FROM matching.profile_source
               WHERE profile_version_id=%s""",
            (first,),
        ).fetchone() == (source_record, grant_id, sha256(BYTES).hexdigest())
        assert conn.execute(
            """SELECT local_id,canonical_text FROM matching.evidence
               WHERE profile_version_id=%s ORDER BY seq_no""",
            (first,),
        ).fetchall() == [("e1", "Experience"), ("e2", "Production Kubernetes monitoring")]
        assert conn.execute(
            "SELECT matching.eligible_profile(%s, 'evaluate')", (first,)
        ).fetchone() == (True,)


def test_authority_revoked_during_parser_never_publishes(scenario, monkeypatch):
    dsn, _, candidate, _, grant = scenario
    parser = persist.parse_document

    def revoke_after_parse(*args, **kwargs):
        document = parser(*args, **kwargs)
        with synthetic_connection(dsn) as conn:
            conn.execute(
                "UPDATE matching.processing_grant SET revoked_at=clock_timestamp() WHERE id=%s",
                (grant,),
            )
        return document

    monkeypatch.setattr(persist, "parse_document", revoke_after_parse)
    with pytest.raises(PermissionError, match="INGEST_AUTHORITY_UNAVAILABLE"):
        _ingest(scenario)
    with synthetic_connection(dsn) as conn:
        assert conn.execute(
            "SELECT count(*) FROM matching.profile_version WHERE candidate_id=%s", (candidate,)
        ).fetchone() == (0,)


def test_mismatching_bytes_never_enter_parser(scenario, monkeypatch):
    _, path, _, _, _ = scenario
    path.write_bytes(BYTES + b" ")
    monkeypatch.setattr(
        "ingestion.parser._run_isolated",
        lambda *_: pytest.fail("mismatched file parsed"),
    )
    with pytest.raises(ParseError, match="SOURCE_HASH_MISMATCH"):
        _ingest(scenario)
