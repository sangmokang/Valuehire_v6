from contextlib import contextmanager
from os import environ
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from adapters.db import synthetic_connection
from integrations.outbox import Delivery, OutboxStore, dispatch_once
from review.store import ReviewStore
from review.values import Feedback


@pytest.fixture
def staging():
    dsn = environ.get("VC_TALENT_TEST_DSN") or environ.get("VC_TALENT_REVIEW_TEST_DSN")
    if not dsn:
        pytest.skip("isolated synthetic PostgreSQL DSN unavailable")
    with synthetic_connection(dsn) as connection:
        yield connection
        connection.rollback()


def _new(connection, table, columns, values, params=()):
    query = sql.SQL("INSERT INTO matching.{} ({}) VALUES ({}) RETURNING id").format(
        sql.Identifier(table), sql.SQL(columns), sql.SQL(values)
    )
    return connection.execute(query, params).fetchone()[0]


@pytest.fixture
def ready(staging):
    release = _new(
        staging,
        "engine_release",
        "manifest_digest, manifest, state, approved_at",
        "%s, '{}', 'APPROVED', now()",
        (uuid4().hex * 2,),
    )
    staging.execute(
        "UPDATE matching.engine_state SET active_release_id = %s, journal_healthy = true, "
        "journal_verified_at = clock_timestamp(), notifications_enabled = false",
        (release,),
    )
    source = f"synthetic-{uuid4()}"
    staging.execute(
        "INSERT INTO matching.source_state(source,scope_hash,health,last_id_snapshot_success,"
        "last_content_snapshot_success) VALUES (%s,'scope','HEALTHY',now(),now())",
        (source,),
    )
    candidate = _new(
        staging,
        "candidate_ref",
        "active,processing_allowed,processing_expires_at",
        "true,true,now() + interval '1 day'",
    )
    record = _new(
        staging,
        "source_record",
        "source,source_ref,subject_hmac,candidate_id,current_hash",
        "%s,'source-fixture',%s,%s,'hash'",
        (source, uuid4().hex * 2, candidate),
    )
    grant = _new(
        staging,
        "processing_grant",
        "source_record_id,purpose,allowed_ops,legal_basis_ref,verified_by,"
        "valid_from,valid_to,retention_until,version",
        "%s,'talent_matching',ARRAY['search','review','notify'],'synthetic','fixture',"
        "now() - interval '1 day',now() + interval '1 day',now() + interval '1 day',1",
        (record,),
    )
    profile = _new(
        staging,
        "profile_version",
        "candidate_id,content_hash,parser_version,preprocess_version,grant_fingerprint",
        "%s,'hash','parser','preprocess','grant'",
        (candidate,),
    )
    staging.execute(
        "UPDATE matching.candidate_ref SET current_profile_version_id = %s WHERE id = %s",
        (profile, candidate),
    )
    staging.execute(
        "INSERT INTO matching.profile_source VALUES (%s,%s,%s,%s,'hash')",
        (profile, candidate, record, grant),
    )
    staging.execute(
        "INSERT INTO matching.evidence(profile_version_id,source_record_id,local_id,section_id,seq_no,"
        "kind,canonical_text,page,block,raw_start,raw_end) "
        "VALUES (%s,%s,'e1','s1',1,'BULLET','Synthetic analyst',1,0,0,17)",
        (profile, record),
    )
    job = _new(staging, "job_ref", "active", "true")
    job_version = _new(
        staging,
        "job_version",
        "job_id,version,jd_hash,rubric_hash,approved_by,approved_at,requirement_snapshot",
        "%s,1,'jd','rubric','fixture',now(),'{}'",
        (job,),
    )
    staging.execute(
        "UPDATE matching.job_ref SET current_job_version_id = %s WHERE id = %s", (job_version, job)
    )
    result = _new(
        staging,
        "match_result",
        "eval_key,candidate_id,profile_version_id,job_id,job_version_id,"
        "release_id,candidate_generation,job_generation,as_of_date,score_min,score_max,"
        "condition_min,condition_max,status,evidence_json",
        "%s,%s,%s,%s,%s,%s,1,1,current_date,0,36,0,10,'HOLD',"
        """'{"requirements":[{"id":"r1","evidence_ids":["e1"],"state":"UNKNOWN"}]}'""",
        (uuid4().hex * 2, candidate, profile, job, job_version, release),
    )
    reviewer = uuid4()
    staging.execute(
        "INSERT INTO matching.reviewer_assignment(reviewer_id,job_version_id) VALUES (%s,%s)",
        (reviewer, job_version),
    )
    event = _new(
        staging,
        "outbox",
        "event_key,event_type,result_id",
        "%s,'MATCH_REVIEW',%s",
        (str(uuid4()), result),
    )
    return reviewer, result, job_version, record, source, event


@contextmanager
def _as_role(connection, role):
    with connection.transaction():
        connection.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(role)))
        yield connection
        connection.execute("RESET ROLE")


def test_real_role_cannot_query_tables_and_assigned_review_rechecks_authority(staging, ready):
    reviewer, result, job_version, record, source, _ = ready
    store = ReviewStore(lambda: _as_role(staging, "matching_review_backend"))
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        _as_role(staging, "matching_review_backend") as connection,
    ):
        connection.execute("SELECT * FROM matching.evidence")
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        _as_role(staging, "matching_outbox_worker") as connection,
    ):
        connection.execute("SELECT matching.review_result(%s,%s)", (reviewer, result))
    assert store.result(uuid4(), result) is None
    assert store.jobs(uuid4()) == []
    assert store.discover(uuid4(), job_version, "analyst", 0) == []
    assert store.result(reviewer, result)["segments"][0]["local_id"] == "e1"
    assert store.results(reviewer, 0, False)[0]["id"] == result
    feedback = Feedback(
        verdict="FOLLOW_UP",
        reason_code="RUBRIC_CORRECTION",
        rationale="Synthetic review",
        adjustment=3,
    )
    assert store.record(uuid4(), result, feedback) is None
    assert store.record(reviewer, result, feedback)
    assert store.result(reviewer, result)["reviews"][0]["adjustment"] == 3

    with staging.transaction():
        staging.execute(
            "UPDATE matching.source_state SET last_id_snapshot_success = now() - interval '2 hours' "
            "WHERE source = %s",
            (source,),
        )
        assert store.result(reviewer, result) is None
        staging.execute(
            "UPDATE matching.source_state SET last_id_snapshot_success = now() WHERE source = %s",
            (source,),
        )
    staging.execute("UPDATE matching.source_record SET revoked_at = now() WHERE id = %s", (record,))
    assert store.result(reviewer, result) is None
    assert store.record(reviewer, result, feedback) is None


def test_lost_ack_is_terminal_in_postgres(staging, ready):
    _, result, _, _, _, event = ready
    store = OutboxStore(lambda: _as_role(staging, "matching_outbox_worker"))
    assert store.claim() is None
    staging.execute("UPDATE matching.engine_state SET notifications_enabled = true")
    sends = []

    def timeout_after_side_effect(notice):
        sends.append(notice)
        assert notice.result_id == result
        raise TimeoutError

    assert (
        dispatch_once(store, timeout_after_side_effect, enabled=True) is Delivery.DELIVERY_UNKNOWN
    )
    assert dispatch_once(store, timeout_after_side_effect, enabled=True) is None
    assert len(sends) == 1
    assert staging.execute(
        "SELECT state FROM matching.outbox WHERE id = %s", (event,)
    ).fetchone() == ("DELIVERY_UNKNOWN",)


def test_expired_started_lease_never_reclaims_and_revoked_pending_is_cancelled(staging, ready):
    _, _, _, record, _, event = ready
    store = OutboxStore(lambda: _as_role(staging, "matching_outbox_worker"))
    staging.execute("UPDATE matching.engine_state SET notifications_enabled = true")
    claim = store.claim()
    assert claim and store.begin(claim)
    staging.execute(
        "UPDATE matching.outbox SET lease_until = now() - interval '1 second' WHERE id = %s",
        (event,),
    )
    assert not store.finish(claim, Delivery.DELIVERED)
    assert store.sweep() == 1
    assert store.claim() is None

    staging.execute(
        "UPDATE matching.outbox SET state = 'PENDING', next_run_at = now() WHERE id = %s", (event,)
    )
    staging.execute("UPDATE matching.source_record SET revoked_at = now() WHERE id = %s", (record,))
    assert store.claim() is None and store.sweep() == 1
    assert staging.execute(
        "SELECT state FROM matching.outbox WHERE id = %s", (event,)
    ).fetchone() == ("CANCELLED",)
