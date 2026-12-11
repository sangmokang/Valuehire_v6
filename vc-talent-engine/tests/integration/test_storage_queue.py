"""Synthetic PostgreSQL tests. Use a dedicated local vc_talent_storage_test database."""

from __future__ import annotations

import os
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from ops.purge import purge_derivatives
from workers.queue import Completion, Queue, RunItem


@pytest.fixture
def database():
    dsn = os.getenv("VC_TALENT_STORAGE_TEST_DSN")
    if not dsn:
        pytest.skip("requires the separately migrated vc_talent_storage_test PostgreSQL database")
    settings = conninfo_to_dict(dsn)
    assert settings.get("dbname") == "vc_talent_storage_test", "use the isolated test database"
    host = settings.get("host", "")
    assert host in ("127.0.0.1", "::1") or host.startswith("/"), "use local staging PostgreSQL"
    return dsn


@pytest.fixture
def scenario(database):
    release, candidate, source_record, grant, profile, job, version = [uuid4() for _ in range(7)]
    source = f"synthetic-{uuid4()}"
    with psycopg.connect(database) as conn:
        conn.execute(
            """INSERT INTO matching.engine_release (id,manifest_digest,manifest,state,approved_at)
               VALUES(%s,%s,'{}','APPROVED',clock_timestamp())""",
            (release, release.hex * 2),
        )
        conn.execute(
            """UPDATE matching.engine_state SET active_release_id=%s, journal_healthy=true,
                      journal_verified_at=clock_timestamp()""",
            (release,),
        )
        conn.execute(
            """INSERT INTO matching.source_state
                   (source,scope_hash,health,last_id_snapshot_success,last_content_snapshot_success)
               VALUES(%s,'synthetic','HEALTHY',clock_timestamp(),clock_timestamp())""",
            (source,),
        )
        conn.execute(
            """INSERT INTO matching.candidate_ref(id,active,processing_allowed,processing_expires_at)
               VALUES(%s,true,true,clock_timestamp() + interval '1 day')""",
            (candidate,),
        )
        conn.execute(
            """INSERT INTO matching.source_record(id,source,source_ref,subject_hmac,candidate_id,current_hash)
               VALUES(%s,%s,'synthetic',%s,%s,'content')""",
            (source_record, source, candidate.hex * 2, candidate),
        )
        conn.execute(
            """INSERT INTO matching.processing_grant
               (id,source_record_id,purpose,allowed_ops,legal_basis_ref,verified_by,valid_from,valid_to,
                retention_until,version)
               VALUES(%s,%s,'talent_matching','{parse,embed,search,evaluate,review,notify}',
                      'fixture','fixture',clock_timestamp()-interval '1 hour',
                      clock_timestamp()+interval '1 day',clock_timestamp()+interval '1 day',1)""",
            (grant, source_record),
        )
        conn.execute(
            """INSERT INTO matching.profile_version(id,candidate_id,content_hash,parser_version,
                   preprocess_version,grant_fingerprint) VALUES(%s,%s,'content','parser','prep','grant')""",
            (profile, candidate),
        )
        conn.execute(
            """INSERT INTO matching.profile_source
                   (profile_version_id,candidate_id,source_record_id,grant_id,source_content_hash)
               VALUES(%s,%s,%s,%s,'content')""",
            (profile, candidate, source_record, grant),
        )
        conn.execute(
            """INSERT INTO matching.evidence
                   (profile_version_id,source_record_id,local_id,section_id,seq_no,kind,canonical_text,raw_start,raw_end)
               VALUES (%s,%s,'e1','sec1',1,'BULLET','Synthetic test evidence',0,23)""",
            (profile, source_record),
        )
        conn.execute("INSERT INTO matching.job_ref(id,active) VALUES(%s,true)", (job,))
        conn.execute(
            """INSERT INTO matching.job_version
                   (id,job_id,version,jd_hash,rubric_hash,approved_by,approved_at,requirement_snapshot)
               VALUES(%s,%s,1,'jd','rubric','fixture',clock_timestamp(),%s)""",
            (version, job, Jsonb({"roots": [{"id": "r1"}]})),
        )
        conn.execute(
            "UPDATE matching.job_ref SET current_job_version_id=%s WHERE id=%s", (version, job)
        )
        conn.execute(
            "UPDATE matching.candidate_ref SET current_profile_version_id=%s WHERE id=%s",
            (profile, candidate),
        )

    def open_as(role, **options):
        conn = psycopg.connect(database, **options)
        conn.execute(psycopg.sql.SQL("SET ROLE {}").format(psycopg.sql.Identifier(role)))
        conn.commit()
        return conn

    dispatch = Queue(lambda: open_as("matching_dispatcher"))
    worker = Queue(lambda: open_as("matching_eval_worker"))
    item = RunItem(profile, version, datetime.now(ZoneInfo("Asia/Seoul")).date())
    completion = Completion(
        20,
        30,
        4,
        5,
        "REVIEW_REQUIRED",
        {"requirements": [{"id": "r1", "evidence_ids": ["e1"], "proposed_state": "MET"}]},
    )

    def run(direction="FORWARD", *, items=None):
        return dispatch.create_run(
            uuid4().hex,
            direction,
            release,
            [item] if items is None else items,
            job_version_id=version if direction == "FORWARD" else None,
        )

    return {
        "dsn": database,
        "run": run,
        "worker": worker,
        "completion": completion,
        "version": version,
        "profile": profile,
        "job": job,
        "grant": grant,
        "source": source,
        "candidate": candidate,
        "open_as": open_as,
        "source_record": source_record,
    }


def test_lease_fence(scenario):
    run_id = scenario["run"]()
    worker = scenario["worker"]
    owner_a = worker.claim(lease_seconds=1)
    assert owner_a and worker.task_input(owner_a)["evidence"][0]["local_id"] == "e1"
    time.sleep(1.05)
    owner_b = worker.claim()
    assert owner_b and owner_a.id == owner_b.id and owner_a.lease_token != owner_b.lease_token
    assert worker.heartbeat(owner_a) is False
    assert worker.task_input(owner_a) is None
    assert worker.complete(owner_a, scenario["completion"]) == "LOST"
    with psycopg.connect(scenario["dsn"]) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM matching.match_result WHERE eval_key=%s",
                (owner_a.logical_key,),
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute("SELECT state FROM matching.job_run WHERE id=%s", (run_id,)).fetchone()[0]
            == "SEALED"
        )
    assert worker.complete(owner_b, scenario["completion"]) == "SUCCEEDED"
    assert worker.complete(owner_b, scenario["completion"]) == "LOST"


def test_run_fanin_late_result_and_zero_run(scenario):
    forward, reverse = scenario["run"](), scenario["run"]("REVERSE")
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner and worker.claim() is None
    assert worker.complete(owner, scenario["completion"]) == "SUCCEEDED"
    late = scenario["run"]("REVERSE")
    empty = scenario["run"](items=[])
    with psycopg.connect(scenario["dsn"]) as conn:
        states = dict(
            conn.execute(
                "SELECT id,state FROM matching.job_run WHERE id=ANY(%s)",
                ([forward, reverse, late, empty],),
            )
        )
        assert states == {
            forward: "COMPLETE",
            reverse: "COMPLETE",
            late: "COMPLETE",
            empty: "NO_CANDIDATES",
        }
        assert (
            conn.execute(
                "SELECT count(DISTINCT result_id) FROM matching.run_item WHERE run_id=ANY(%s)",
                ([forward, reverse, late],),
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM matching.outbox WHERE run_id=ANY(%s)",
                ([forward, reverse, late, empty],),
            ).fetchone()[0]
            == 4
        )


def test_sweeper_resolves_exhausted_lease(scenario):
    run_id = scenario["run"]()
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner
    with psycopg.connect(scenario["dsn"]) as conn:
        conn.execute(
            "UPDATE matching.task SET attempts=5,lease_until=clock_timestamp()-interval '1 second' WHERE id=%s",
            (owner.id,),
        )
    worker.sweep()
    with psycopg.connect(scenario["dsn"]) as conn:
        assert (
            conn.execute("SELECT state FROM matching.job_run WHERE id=%s", (run_id,)).fetchone()[0]
            == "FAILED"
        )
        assert (
            conn.execute(
                "SELECT terminal_state FROM matching.run_item WHERE run_id=%s", (run_id,)
            ).fetchone()[0]
            == "DEAD"
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM matching.outbox WHERE run_id=%s", (run_id,)
            ).fetchone()[0]
            == 1
        )


def wait_for_database_lock(dsn, application_name):
    deadline = time.monotonic() + 3
    with psycopg.connect(dsn, autocommit=True) as conn:
        while time.monotonic() < deadline:
            if conn.execute(
                "SELECT 1 FROM pg_stat_activity WHERE application_name=%s AND wait_event_type='Lock'",
                (application_name,),
            ).fetchone():
                return
            time.sleep(0.01)
    pytest.fail("the second PostgreSQL connection never reached the authority lock")


def test_close_wins_against_concurrent_completion(scenario):
    run_id = scenario["run"]()
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner
    completion_worker = Queue(
        lambda: scenario["open_as"]("matching_eval_worker", application_name="vc_test_finish_wait")
    )

    def finish():
        return completion_worker.complete(owner, scenario["completion"])

    with ThreadPoolExecutor(max_workers=1) as pool:
        with psycopg.connect(scenario["dsn"]) as closing:
            closing.execute(
                "UPDATE matching.job_ref SET active=false,generation=generation+1 WHERE id=%s",
                (scenario["job"],),
            )
            completing = pool.submit(finish)
            wait_for_database_lock(scenario["dsn"], "vc_test_finish_wait")
        assert completing.result(timeout=5) == "CANCELLED"
    with psycopg.connect(scenario["dsn"]) as conn:
        assert (
            conn.execute("SELECT state FROM matching.job_run WHERE id=%s", (run_id,)).fetchone()[0]
            == "CANCELLED"
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM matching.match_result WHERE eval_key=%s", (owner.logical_key,)
            ).fetchone()[0]
            == 0
        )


def test_completion_wins_then_close_hides_result(scenario):
    scenario["run"]()
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner

    def close():
        with psycopg.connect(scenario["dsn"], application_name="vc_test_close_wait") as conn:
            conn.execute(
                "UPDATE matching.job_ref SET active=false,generation=generation+1 WHERE id=%s",
                (scenario["job"],),
            )

    with ThreadPoolExecutor(max_workers=1) as pool:
        with psycopg.connect(scenario["dsn"]) as finishing:
            state = finishing.execute(
                "SELECT matching.complete_task(%s,%s,20,30,4,5,'REVIEW_REQUIRED',%s)",
                (owner.id, owner.lease_token, Jsonb(scenario["completion"].evidence)),
            ).fetchone()[0]
            assert state == "SUCCEEDED"
            assert (
                finishing.execute(
                    "SELECT count(*) FROM matching.live_results WHERE eval_key=%s",
                    (owner.logical_key,),
                ).fetchone()[0]
                == 1
            )
            closing = pool.submit(close)
            wait_for_database_lock(scenario["dsn"], "vc_test_close_wait")
        closing.result(timeout=5)
    with psycopg.connect(scenario["dsn"]) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM matching.live_results WHERE eval_key=%s", (owner.logical_key,)
            ).fetchone()[0]
            == 0
        )


@pytest.mark.parametrize("block", ["freshness", "grant", "newer_grant", "journal", "subject"])
def test_authority_change_blocks_input_commit_and_search(scenario, block):
    scenario["run"]()
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner
    with psycopg.connect(scenario["dsn"]) as conn:
        if block == "freshness":
            conn.execute(
                """UPDATE matching.source_state SET last_id_snapshot_success=clock_timestamp()-interval '76 min'
                   WHERE source=%s""",
                (scenario["source"],),
            )
        elif block == "grant":
            conn.execute(
                "UPDATE matching.processing_grant SET revoked_at=clock_timestamp() WHERE id=%s",
                (scenario["grant"],),
            )
        elif block == "newer_grant":
            conn.execute(
                """INSERT INTO matching.processing_grant
                   (source_record_id,purpose,allowed_ops,legal_basis_ref,verified_by,valid_from,
                    valid_to,retention_until,version)
                   SELECT source_record_id,purpose,ARRAY['parse'],legal_basis_ref,verified_by,
                          clock_timestamp(),valid_to,retention_until,version+1
                   FROM matching.processing_grant WHERE id=%s""",
                (scenario["grant"],),
            )
        elif block == "journal":
            conn.execute(
                "UPDATE matching.engine_state SET journal_verified_at=clock_timestamp()-interval '6 min'"
            )
        else:
            conn.execute(
                """INSERT INTO matching.revocation(journal_id,subject_hmac,identity_key_version,scope,generation,effective_at)
                   VALUES(%s,%s,'v1','subject',1,clock_timestamp())""",
                (uuid4(), scenario["candidate"].hex * 2),
            )
        assert not conn.execute(
            "SELECT matching.eligible_profile(%s,'search')", (scenario["profile"],)
        ).fetchone()[0]
    assert worker.task_input(owner) is None
    assert worker.complete(owner, scenario["completion"]) == "CANCELLED"


def test_cross_role_denial_and_foreign_profile_provenance(scenario):
    with scenario["open_as"]("matching_eval_worker") as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("SELECT canonical_text FROM matching.evidence")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("UPDATE matching.processing_grant SET valid_to='infinity'")
        with pytest.raises(psycopg.errors.InsufficientPrivilege), conn.transaction():
            conn.execute("SELECT matching.seal_run(%s)", (uuid4(),))
    with psycopg.connect(scenario["dsn"]) as conn:
        wrong_candidate = conn.execute(
            "INSERT INTO matching.candidate_ref DEFAULT VALUES RETURNING id"
        ).fetchone()[0]
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            conn.execute(
                "UPDATE matching.candidate_ref SET current_profile_version_id=%s WHERE id=%s",
                (scenario["profile"], wrong_candidate),
            )


def test_invalid_evidence_cannot_leave_a_result_or_terminal_task(scenario):
    scenario["run"]()
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner
    out_of_profile = Completion(
        20,
        30,
        4,
        5,
        "REVIEW_REQUIRED",
        {"requirements": [{"id": "r1", "evidence_ids": ["e2"], "proposed_state": "MET"}]},
    )
    with pytest.raises(psycopg.errors.CheckViolation):
        worker.complete(owner, out_of_profile)
    with psycopg.connect(scenario["dsn"]) as conn:
        assert (
            conn.execute(
                "SELECT count(*) FROM matching.match_result WHERE eval_key=%s", (owner.logical_key,)
            ).fetchone()[0]
            == 0
        )
        assert (
            conn.execute("SELECT state FROM matching.task WHERE id=%s", (owner.id,)).fetchone()[0]
            == "LEASED"
        )
    assert worker.complete(owner, scenario["completion"]) == "SUCCEEDED"


def test_approved_replay_does_not_reuse_technical_failure(scenario):
    first_run = scenario["run"]()
    worker = scenario["worker"]
    first_owner = worker.claim()
    assert first_owner
    assert worker.fail(first_owner, error_code="MODEL_SCHEMA_INVALID", retryable=False) == "DEAD"
    stale_run = scenario["run"]("REVERSE")
    assert worker.claim() is None
    with psycopg.connect(scenario["dsn"]) as conn:
        states = dict(
            conn.execute(
                "SELECT run_id,terminal_state FROM matching.run_item WHERE run_id=ANY(%s)",
                ([first_run, stale_run],),
            )
        )
        assert states == {first_run: "TECH_ERROR", stale_run: "TECH_ERROR"}
        conn.execute(
            "INSERT INTO matching.task_replay_approval(logical_key,cycle,approved_by) VALUES(%s,2,'fixture')",
            (first_owner.logical_key,),
        )
    scenario["run"]()
    replay = worker.claim()
    assert replay and replay.id != first_owner.id and replay.logical_key == first_owner.logical_key
    assert worker.complete(replay, scenario["completion"]) == "SUCCEEDED"


@pytest.mark.parametrize("reapprove", [False, True])
def test_applied_revocation_purges_derivatives_and_keeps_run_totals(scenario, reapprove):
    run_id = scenario["run"]()
    worker = scenario["worker"]
    owner = worker.claim()
    assert owner
    assert worker.complete(owner, scenario["completion"]) == "SUCCEEDED"
    cached_run = scenario["run"]("REVERSE")
    request = uuid4()
    connect = lambda: scenario["open_as"]("matching_purge_worker")
    with psycopg.connect(scenario["dsn"]) as conn:
        result = conn.execute(
            "SELECT id FROM matching.match_result WHERE eval_key=%s",
            (owner.logical_key,),
        ).fetchone()[0]
        conn.execute(
            """INSERT INTO matching.structured_profile(profile_version_id,structure_digest,career_spans_json)
               VALUES(%s,'fixture','[]')""",
            (scenario["profile"],),
        )
        conn.execute(
            """INSERT INTO matching.embedding(profile_version_id,chunk_id,model_digest,preprocess_version,embedding)
               VALUES(%s,'c1','fixture','fixture',%s::extensions.vector)""",
            (scenario["profile"], "[1," + ",".join(["0"] * 1023) + "]"),
        )
        conn.execute(
            """INSERT INTO matching.review(result_id,reviewer_id,verdict,reason_code)
               VALUES(%s,'fixture','FOLLOW_UP','MISSING_DATA')""",
            (result,),
        )
        conn.execute(
            "UPDATE matching.engine_state SET journal_sequence=0, journal_healthy=false",
        )
        conn.execute(
            """INSERT INTO matching.revocation(journal_id,subject_hmac,identity_key_version,scope,
                   generation,effective_at) VALUES(%s,%s,'v1','subject',1,clock_timestamp())""",
            (request, scenario["candidate"].hex * 2),
        )
    assert purge_derivatives(connect, request) == (0, "JOURNAL_UNVERIFIED")
    with psycopg.connect(scenario["dsn"]) as conn:
        conn.execute(
            """UPDATE matching.engine_state SET journal_sequence=1,journal_verified_at=clock_timestamp()""",
        )
    assert purge_derivatives(connect, request) == (0, "REQUEST_UNAVAILABLE")
    with psycopg.connect(scenario["dsn"]) as conn:
        conn.execute("INSERT INTO matching.revocation_event(journal_id) VALUES(%s)", (request,))
        conn.execute(
            """UPDATE matching.processing_grant SET revoked_at=clock_timestamp()
               WHERE id=%s""",
            (scenario["grant"],),
        )
        rebuilt = None
        if reapprove:
            new_grant = conn.execute(
                """INSERT INTO matching.processing_grant(
                       source_record_id,purpose,allowed_ops,legal_basis_ref,verified_by,
                       valid_from,valid_to,retention_until,version
                   )
                   SELECT source_record_id,purpose,allowed_ops,'reapproval',verified_by,
                          clock_timestamp(),valid_to,retention_until,2
                   FROM matching.processing_grant WHERE id=%s RETURNING id""",
                (scenario["grant"],),
            ).fetchone()[0]
            rebuilt = conn.execute(
                """INSERT INTO matching.profile_version(
                       candidate_id,content_hash,parser_version,preprocess_version,grant_fingerprint
                   ) VALUES(%s,'content','parser','prep','new_grant') RETURNING id""",
                (scenario["candidate"],),
            ).fetchone()[0]
            conn.execute(
                """INSERT INTO matching.profile_source VALUES (%s,%s,%s,%s,'content')""",
                (rebuilt, scenario["candidate"], scenario["source_record"], new_grant),
            )
            conn.execute(
                """INSERT INTO matching.revocation(
                       journal_id,subject_hmac,identity_key_version,scope,generation,
                       effective_at,operation,grant_ref
                   ) VALUES(%s,%s,'v1','subject',2,clock_timestamp(),'SUPERSEDE',%s)""",
                (uuid4(), scenario["candidate"].hex * 2, new_grant),
            )
            conn.execute(
                """UPDATE matching.candidate_ref
                   SET current_profile_version_id=%s,generation=generation+1 WHERE id=%s""",
                (rebuilt, scenario["candidate"]),
            )
            conn.execute("UPDATE matching.engine_state SET journal_sequence=2,journal_healthy=true")
    assert purge_derivatives(connect, request, max_profiles=1) == (1, "BATCH_LIMIT")
    assert purge_derivatives(connect, request) == (0, "COMPLETE")
    assert purge_derivatives(connect, request) == (0, "COMPLETE")
    with psycopg.connect(scenario["dsn"]) as conn:
        assert conn.execute(
            """SELECT NOT EXISTS (SELECT 1 FROM matching.evidence WHERE profile_version_id=%(profile)s)
                 AND NOT EXISTS (SELECT 1 FROM matching.embedding WHERE profile_version_id=%(profile)s)
                 AND NOT EXISTS (SELECT 1 FROM matching.structured_profile WHERE profile_version_id=%(profile)s)
                 AND NOT EXISTS (SELECT 1 FROM matching.profile_version WHERE id=%(profile)s)
                 AND NOT EXISTS (SELECT 1 FROM matching.task WHERE profile_version_id=%(profile)s)
                 AND NOT EXISTS (SELECT 1 FROM matching.match_result WHERE profile_version_id=%(profile)s)
                 AND NOT EXISTS (SELECT 1 FROM matching.review WHERE result_id=%(result)s)""",
            {"profile": scenario["profile"], "result": result},
        ).fetchone()[0]
        items = conn.execute(
            """SELECT terminal_state,result_id,task_id,logical_key FROM matching.run_item
               WHERE run_id=ANY(%s)""",
            ([run_id, cached_run],),
        ).fetchall()
        assert len(items) == 2
        assert all(
            state == "SUCCEEDED" and result is None and task is None and key != owner.logical_key
            for state, result, task, key in items
        )
        assert dict(
            conn.execute(
                "SELECT id,state FROM matching.job_run WHERE id=ANY(%s)",
                ([run_id, cached_run],),
            )
        ) == {run_id: "COMPLETE", cached_run: "COMPLETE"}
        assert dict(
            conn.execute(
                "SELECT run_id,state FROM matching.outbox WHERE run_id=ANY(%s)",
                ([run_id, cached_run],),
            )
        ) == {run_id: "CANCELLED", cached_run: "CANCELLED"}
        if rebuilt is not None:
            assert conn.execute(
                "SELECT matching.eligible_profile(%s,'search')",
                (rebuilt,),
            ).fetchone()[0]
        assert conn.execute(
            """SELECT derivative_purged_at IS NOT NULL AND purge_state='PENDING'
               FROM matching.revocation WHERE journal_id=%s""",
            (request,),
        ).fetchone()[0]


def test_approved_job_revisions_are_atomic_and_close_is_idempotent(scenario):
    from benchmark.fixtures import JOB_TEXT, rubric
    from workers.jobs import approve_job, close_job

    def connect():
        return psycopg.connect(scenario["dsn"])

    job_id, approver = uuid4(), uuid4()
    golden_sample = rubric()
    with pytest.raises(ValueError, match="quote"):
        approve_job(
            connect,
            approver_id=approver,
            jd_text="Missing approved quotes",
            rubric=golden_sample,
            job_id=job_id,
        )
    with connect() as conn:
        assert (
            conn.execute("SELECT 1 FROM matching.job_ref WHERE id=%s", (job_id,)).fetchone() is None
        )
    first = approve_job(
        connect,
        approver_id=approver,
        jd_text=JOB_TEXT,
        rubric=golden_sample,
        job_id=job_id,
    )
    duplicate = approve_job(
        connect,
        approver_id=approver,
        jd_text=JOB_TEXT,
        rubric=golden_sample,
        job_id=job_id,
    )
    assert first == duplicate
    second = approve_job(
        connect,
        approver_id=approver,
        jd_text=JOB_TEXT + " 추가 합성 안내.",
        rubric=golden_sample,
        job_id=job_id,
    )
    assert (first.version, second.version) == (1, 2) and second.version_id != first.version_id
    with connect() as conn:
        assert conn.execute(
            "SELECT matching.eligible_job(%s), matching.eligible_job(%s)",
            (first.version_id, second.version_id),
        ).fetchone() == (False, True)
        assert conn.execute(
            "SELECT count(*) FROM matching.requirement WHERE job_version_id=%s",
            (second.version_id,),
        ).fetchone()[0] == len(golden_sample.roots)
        assert (
            conn.execute(
                "SELECT generation FROM matching.job_ref WHERE id=%s",
                (job_id,),
            ).fetchone()[0]
            == 3
        )
    assert close_job(connect, job_id=job_id, approver_id=approver)
    assert not close_job(connect, job_id=job_id, approver_id=approver)
    with connect() as conn:
        assert (
            conn.execute(
                "SELECT matching.eligible_job(%s)",
                (second.version_id,),
            ).fetchone()[0]
            is False
        )
        assert (
            conn.execute(
                "SELECT generation FROM matching.job_ref WHERE id=%s",
                (job_id,),
            ).fetchone()[0]
            == 4
        )
