BEGIN;

CREATE TABLE matching.match_result (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    eval_key text UNIQUE NOT NULL CHECK (eval_key ~ '^[0-9a-f]{64}$'),
    candidate_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    job_id uuid NOT NULL,
    job_version_id uuid NOT NULL,
    release_id uuid NOT NULL REFERENCES matching.engine_release,
    candidate_generation bigint NOT NULL CHECK (candidate_generation > 0),
    job_generation bigint NOT NULL CHECK (job_generation > 0),
    as_of_date date NOT NULL,
    score_min integer NOT NULL CHECK (score_min BETWEEN 0 AND 90),
    score_max integer NOT NULL CHECK (score_max BETWEEN score_min AND 90),
    condition_min integer NOT NULL CHECK (condition_min BETWEEN 0 AND 10),
    condition_max integer NOT NULL CHECK (condition_max BETWEEN condition_min AND 10),
    status text NOT NULL CHECK (status IN ('REVIEW_READY','HOLD','KO_PROPOSED','REVIEW_REQUIRED','BELOW_REVIEW_THRESHOLD')),
    evidence_json jsonb NOT NULL CHECK (jsonb_typeof(evidence_json) = 'object'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (profile_version_id, candidate_id) REFERENCES matching.profile_version (id, candidate_id),
    FOREIGN KEY (job_version_id, job_id) REFERENCES matching.job_version (id, job_id)
);
CREATE TABLE matching.job_run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_version_id uuid REFERENCES matching.job_version,
    trigger_key text UNIQUE NOT NULL CHECK (length(trigger_key) BETWEEN 1 AND 160),
    trigger text NOT NULL CHECK (trigger IN ('FORWARD','REVERSE')),
    release_id uuid NOT NULL REFERENCES matching.engine_release,
    state text NOT NULL DEFAULT 'OPEN' CHECK (state IN
        ('OPEN','SEALED','COMPLETE','PARTIAL','FAILED','CANCELLED','NO_CANDIDATES')),
    sealed_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    finished_at timestamptz,
    CHECK ((trigger = 'FORWARD') = (job_version_id IS NOT NULL)),
    CHECK ((state = 'OPEN') = (sealed_at IS NULL)),
    CHECK ((state IN ('OPEN','SEALED')) = (finished_at IS NULL))
);
CREATE TABLE matching.task (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    work_key text UNIQUE NOT NULL,
    logical_key text NOT NULL CHECK (logical_key ~ '^[0-9a-f]{64}$'),
    type text NOT NULL CHECK (type = 'EVAL_CANDIDATE'),
    candidate_id uuid NOT NULL,
    profile_version_id uuid NOT NULL,
    job_id uuid NOT NULL,
    job_version_id uuid NOT NULL,
    release_id uuid NOT NULL REFERENCES matching.engine_release,
    candidate_generation bigint NOT NULL CHECK (candidate_generation > 0),
    job_generation bigint NOT NULL CHECK (job_generation > 0),
    as_of_date date NOT NULL,
    cycle integer NOT NULL CHECK (cycle > 0),
    state text NOT NULL DEFAULT 'PENDING' CHECK
        (state IN ('PENDING','LEASED','RETRY_WAIT','SUCCEEDED','DEAD','CANCELLED')),
    priority smallint NOT NULL DEFAULT 0 CHECK (priority BETWEEN 0 AND 100),
    attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
    next_run_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    lease_until timestamptz,
    lease_token uuid,
    result_id uuid REFERENCES matching.match_result,
    last_error_code text CHECK (last_error_code ~ '^[A-Z_]{1,48}$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    FOREIGN KEY (profile_version_id, candidate_id) REFERENCES matching.profile_version (id, candidate_id),
    FOREIGN KEY (job_version_id, job_id) REFERENCES matching.job_version (id, job_id),
    UNIQUE (id, logical_key),
    CHECK ((state = 'LEASED') = (lease_until IS NOT NULL AND lease_token IS NOT NULL)),
    CHECK ((lease_until IS NULL) = (lease_token IS NULL)),
    CHECK ((state = 'SUCCEEDED') = (result_id IS NOT NULL))
);
CREATE INDEX task_due ON matching.task (priority DESC, next_run_at, id)
    WHERE state IN ('PENDING','RETRY_WAIT','LEASED');
CREATE UNIQUE INDEX one_active_cycle ON matching.task (logical_key)
    WHERE state IN ('PENDING','RETRY_WAIT','LEASED');
CREATE TABLE matching.task_replay_approval (
    logical_key text NOT NULL CHECK (logical_key ~ '^[0-9a-f]{64}$'),
    cycle integer NOT NULL CHECK (cycle > 1),
    approved_by text NOT NULL CHECK (length(approved_by) BETWEEN 1 AND 128),
    approved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (logical_key, cycle)
);
CREATE TABLE matching.run_item (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid NOT NULL REFERENCES matching.job_run ON DELETE CASCADE,
    logical_key text NOT NULL,
    task_id uuid,
    result_id uuid REFERENCES matching.match_result,
    terminal_state text CHECK (terminal_state IN ('SUCCEEDED','CANCELLED','DEAD','TECH_ERROR')),
    stage_ranks jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(stage_ranks) = 'object'),
    reason_code text CHECK (reason_code ~ '^[A-Z_]{1,48}$'),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (run_id, logical_key),
    FOREIGN KEY (task_id, logical_key) REFERENCES matching.task (id, logical_key),
    CHECK (task_id IS NOT NULL OR terminal_state IS NOT NULL),
    CONSTRAINT run_item_result_matches_terminal CHECK (
        (result_id IS NOT NULL) = COALESCE(terminal_state = 'SUCCEEDED', false)
    )
);
CREATE INDEX run_item_task ON matching.run_item (task_id, run_id);
CREATE TABLE matching.review (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    result_id uuid NOT NULL REFERENCES matching.match_result ON DELETE CASCADE,
    reviewer_id text NOT NULL,
    verdict text NOT NULL,
    reason_code text NOT NULL CHECK (reason_code ~ '^[A-Z_]{1,48}$'),
    approved_override boolean NOT NULL DEFAULT false,
    reviewed_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE matching.outbox (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    event_key text UNIQUE NOT NULL,
    event_type text NOT NULL,
    run_id uuid REFERENCES matching.job_run ON DELETE CASCADE,
    result_id uuid REFERENCES matching.match_result ON DELETE CASCADE,
    payload jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(payload) = 'object'),
    state text NOT NULL DEFAULT 'PENDING' CHECK (state IN
        ('PENDING','LEASED','RETRY_WAIT','DELIVERED','DELIVERY_UNKNOWN','CANCELLED','DEAD')),
    attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
    next_run_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    lease_token uuid,
    lease_until timestamptz,
    CHECK (run_id IS NOT NULL OR result_id IS NOT NULL),
    CHECK ((state = 'LEASED') = (lease_token IS NOT NULL AND lease_until IS NOT NULL)),
    CHECK ((lease_token IS NULL) = (lease_until IS NULL))
);
CREATE VIEW matching.live_results WITH (security_barrier = true) AS
    SELECT r.* FROM matching.match_result r
    WHERE matching.eligible_evaluation(
        r.profile_version_id, r.job_version_id, r.release_id,
        r.candidate_generation, r.job_generation, 'review'
    );

-- Authority rows are acquired before task and run rows. Authority writers that touch
-- these rows must follow this same order.
CREATE FUNCTION matching.lock_authority(candidate uuid, job uuid, profile uuid)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, matching, pg_temp AS $$
BEGIN
    PERFORM 1 FROM matching.engine_state WHERE singleton FOR SHARE;
    PERFORM 1 FROM matching.candidate_ref c WHERE c.id = candidate FOR SHARE;
    PERFORM 1 FROM matching.job_ref j WHERE j.id = job FOR SHARE;
    PERFORM s.source FROM matching.source_state s WHERE EXISTS (
        SELECT 1 FROM matching.profile_source ps
        JOIN matching.source_record r ON r.id = ps.source_record_id
        WHERE ps.profile_version_id = profile AND r.source = s.source
    ) ORDER BY s.source FOR SHARE;
    PERFORM r.id FROM matching.source_record r WHERE EXISTS (
        SELECT 1 FROM matching.profile_source ps
        WHERE ps.profile_version_id = profile AND ps.source_record_id = r.id
    ) ORDER BY r.id FOR SHARE;
    PERFORM g.id FROM matching.processing_grant g WHERE EXISTS (
        SELECT 1 FROM matching.profile_source ps
        WHERE ps.profile_version_id = profile AND ps.grant_id = g.id
    ) ORDER BY g.id FOR SHARE;
END;
$$;

CREATE FUNCTION matching.finalize_run(target_run uuid)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE
    current_state text;
    total bigint;
    pending bigint;
    successful bigint;
    cancelled bigint;
    terminal text;
BEGIN
    SELECT r.state INTO current_state FROM matching.job_run r WHERE r.id = target_run FOR UPDATE;
    IF current_state IS DISTINCT FROM 'SEALED' THEN
        RETURN;
    END IF;
    SELECT count(*), count(*) FILTER (WHERE i.terminal_state IS NULL),
           count(*) FILTER (WHERE i.terminal_state = 'SUCCEEDED'),
           count(*) FILTER (WHERE i.terminal_state = 'CANCELLED')
      INTO total, pending, successful, cancelled
      FROM matching.run_item i WHERE i.run_id = target_run;
    IF pending > 0 THEN
        RETURN;
    END IF;
    terminal := CASE
      WHEN total = 0 THEN 'NO_CANDIDATES'
      WHEN successful = total THEN 'COMPLETE'
      WHEN cancelled = total THEN 'CANCELLED'
      WHEN successful > 0 THEN 'PARTIAL'
      ELSE 'FAILED' END;
    UPDATE matching.job_run SET state = terminal, finished_at = clock_timestamp() WHERE id = target_run;
    INSERT INTO matching.outbox(event_key, event_type, run_id, payload)
    VALUES (target_run::text || ':terminal', 'RUN_TERMINAL', target_run,
            jsonb_build_object('run_id', target_run))
    ON CONFLICT (event_key) DO NOTHING;
END;
$$;

CREATE FUNCTION matching.resolve_items(target_task uuid, terminal text, result uuid DEFAULT NULL)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE affected_run uuid;
BEGIN
    FOR affected_run IN
        SELECT i.run_id FROM matching.run_item i
        WHERE i.task_id = target_task AND i.terminal_state IS NULL
        GROUP BY i.run_id ORDER BY i.run_id
    LOOP
        PERFORM 1 FROM matching.job_run r WHERE r.id = affected_run FOR UPDATE;
        UPDATE matching.run_item SET terminal_state = terminal, result_id = result
        WHERE task_id = target_task AND run_id = affected_run AND terminal_state IS NULL;
        PERFORM matching.finalize_run(affected_run);
    END LOOP;
END;
$$;

CREATE FUNCTION matching.evaluation_key(profile uuid, job_version uuid, release uuid, as_of date)
RETURNS text LANGUAGE sql STABLE SET search_path = pg_catalog, matching, extensions, pg_temp AS $$
    SELECT encode(extensions.digest(convert_to(jsonb_build_array(
        c.id, c.generation, p.id, p.content_hash, p.grant_fingerprint,
        j.id, j.generation, v.id, v.jd_hash, v.rubric_hash, er.manifest_digest,
        to_char(as_of, 'YYYY-MM-DD')
    )::text, 'UTF8'), 'sha256'), 'hex')
    FROM matching.profile_version p
    JOIN matching.candidate_ref c ON c.id = p.candidate_id
    JOIN matching.job_version v ON v.id = job_version
    JOIN matching.job_ref j ON j.id = v.job_id
    JOIN matching.engine_release er ON er.id = release
    WHERE p.id = profile;
$$;

-- A dispatcher opens a run, subscribes items, and seals it in the same
-- transaction. Sort item inputs and retry SQLSTATE 40P01/40001 on contention.
CREATE FUNCTION matching.open_run(
    run_trigger text, direction text, release uuid, job_version uuid DEFAULT NULL
)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE run_id uuid;
BEGIN
    IF direction NOT IN ('FORWARD','REVERSE') OR run_trigger IS NULL THEN
        RAISE EXCEPTION 'invalid run';
    END IF;
    PERFORM 1 FROM matching.engine_state s WHERE s.singleton AND s.journal_healthy
        AND s.active_release_id = release
        AND s.journal_verified_at > clock_timestamp() - interval '5 minutes'
        FOR SHARE;
    IF NOT FOUND THEN RAISE EXCEPTION 'inactive engine release'; END IF;
    IF direction = 'FORWARD' AND NOT matching.eligible_job(job_version) THEN
        RAISE EXCEPTION 'inactive job';
    END IF;
    INSERT INTO matching.job_run (trigger_key, trigger, release_id, job_version_id)
    VALUES (run_trigger, direction, release, job_version)
    ON CONFLICT (trigger_key) DO NOTHING RETURNING id INTO run_id;
    IF run_id IS NULL THEN
        SELECT id INTO run_id FROM matching.job_run
        WHERE trigger_key = run_trigger AND trigger = direction AND release_id = release
          AND job_version_id IS NOT DISTINCT FROM job_version;
    END IF;
    IF run_id IS NULL THEN RAISE EXCEPTION 'trigger identity conflict'; END IF;
    RETURN run_id;
END;
$$;

CREATE FUNCTION matching.subscribe(
    run uuid, profile uuid, target_version uuid, as_of date, work_priority smallint,
    ranks jsonb DEFAULT '{}', reason text DEFAULT NULL
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, extensions, pg_temp AS $$
DECLARE
    run_row matching.job_run%ROWTYPE;
    work matching.task%ROWTYPE;
    profile_row matching.profile_version%ROWTYPE;
    job_row matching.job_version%ROWTYPE;
    candidate_gen bigint;
    job_gen bigint;
    key text;
    cached uuid;
    approved_cycle integer;
    terminal text;
BEGIN
    SELECT * INTO STRICT run_row FROM matching.job_run WHERE id = run;
    SELECT * INTO STRICT profile_row FROM matching.profile_version WHERE id = profile;
    SELECT * INTO STRICT job_row FROM matching.job_version WHERE id = target_version;
    IF run_row.trigger = 'FORWARD' AND run_row.job_version_id <> target_version THEN
        RAISE EXCEPTION 'item job does not belong to forward run';
    END IF;
    IF as_of IS NULL OR as_of > (clock_timestamp() AT TIME ZONE 'Asia/Seoul')::date THEN
        RAISE EXCEPTION 'invalid assessment date';
    END IF;
    PERFORM matching.lock_authority(profile_row.candidate_id, job_row.job_id, profile);
    SELECT generation INTO candidate_gen FROM matching.candidate_ref WHERE id = profile_row.candidate_id;
    SELECT generation INTO job_gen FROM matching.job_ref WHERE id = job_row.job_id;
    key := matching.evaluation_key(profile, target_version, run_row.release_id, as_of);
    IF EXISTS (SELECT 1 FROM matching.run_item WHERE run_id = run AND logical_key = key) THEN
        RETURN key;
    END IF;
    IF matching.eligible_evaluation(profile, target_version, run_row.release_id, candidate_gen, job_gen, 'evaluate') THEN
        -- The transaction-level key lock serializes duplicate inserts. Task and
        -- run locks still serialize late subscription with terminal completion.
        PERFORM pg_advisory_xact_lock(hashtextextended(key, 9041));
        SELECT * INTO work FROM matching.task
        WHERE logical_key = key ORDER BY cycle DESC LIMIT 1 FOR UPDATE;
        SELECT r.id INTO cached FROM matching.match_result r WHERE r.eval_key = key;
        SELECT COALESCE(max(a.cycle), 1) INTO approved_cycle
        FROM matching.task_replay_approval a WHERE a.logical_key = key;
        IF cached IS NOT NULL THEN
            terminal := 'SUCCEEDED';
        ELSIF work.state IN ('DEAD','CANCELLED') AND approved_cycle <= work.cycle THEN
            terminal := CASE WHEN work.last_error_code IN ('MODEL_ERROR','MODEL_TIMEOUT','MODEL_SCHEMA_INVALID','INVALID_RUBRIC')
                THEN 'TECH_ERROR' ELSE work.state END;
        ELSIF work.id IS NULL OR work.state IN ('DEAD','CANCELLED') THEN
            INSERT INTO matching.task (
                work_key, logical_key, type, candidate_id, profile_version_id, job_id, job_version_id,
                release_id, candidate_generation, job_generation, as_of_date, cycle, priority
            ) VALUES (
                'EVAL_CANDIDATE:' || key || ':' || approved_cycle::text, key, 'EVAL_CANDIDATE', profile_row.candidate_id,
                profile, job_row.job_id, target_version, run_row.release_id, candidate_gen, job_gen, as_of,
                approved_cycle, work_priority
            ) RETURNING * INTO work;
        END IF;
    ELSE
        terminal := 'CANCELLED';
    END IF;
    PERFORM 1 FROM matching.job_run r WHERE r.id = run AND r.state = 'OPEN' FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'run is sealed';
    END IF;
    INSERT INTO matching.run_item(run_id, logical_key, task_id, result_id, terminal_state, stage_ranks, reason_code)
    VALUES (run, key, work.id, cached, terminal, ranks, reason)
    ON CONFLICT (run_id, logical_key) DO NOTHING;
    RETURN key;
END;
$$;

CREATE FUNCTION matching.seal_run(target_run uuid)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
BEGIN
    UPDATE matching.job_run SET state = 'SEALED', sealed_at = clock_timestamp()
    WHERE id = target_run AND state = 'OPEN';
    PERFORM matching.finalize_run(target_run);
END;
$$;

CREATE FUNCTION matching.claim_task(lease_seconds integer DEFAULT 180)
RETURNS SETOF matching.task
LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
BEGIN
    IF lease_seconds IS NULL OR lease_seconds NOT BETWEEN 1 AND 180 THEN
        RAISE EXCEPTION 'invalid lease';
    END IF;
    RETURN QUERY
    WITH picked AS (
        SELECT t.id FROM matching.task t
        WHERE t.attempts < 5
          AND ((t.state IN ('PENDING','RETRY_WAIT') AND t.next_run_at <= clock_timestamp())
               OR (t.state = 'LEASED' AND t.lease_until <= clock_timestamp()))
          AND matching.eligible_evaluation(t.profile_version_id, t.job_version_id, t.release_id,
                  t.candidate_generation, t.job_generation, 'evaluate')
        ORDER BY t.priority + LEAST(100, extract(epoch FROM clock_timestamp() - t.created_at) / 600) DESC,
                 t.next_run_at, t.id
        FOR UPDATE SKIP LOCKED LIMIT 1
    )
    UPDATE matching.task t SET state = 'LEASED', attempts = attempts + 1,
        lease_until = clock_timestamp() + make_interval(secs => lease_seconds),
        lease_token = gen_random_uuid()
    FROM picked WHERE t.id = picked.id RETURNING t.*;
END;
$$;

CREATE FUNCTION matching.heartbeat(target_task uuid, token uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
BEGIN
    UPDATE matching.task t SET lease_until = clock_timestamp() + interval '180 seconds'
    WHERE t.id = target_task AND t.state = 'LEASED' AND t.lease_token = token
        AND t.lease_until > clock_timestamp()
        AND matching.eligible_evaluation(t.profile_version_id, t.job_version_id, t.release_id,
            t.candidate_generation, t.job_generation, 'evaluate');
    RETURN FOUND;
END;
$$;

CREATE FUNCTION matching.task_input(target_task uuid, token uuid)
RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
    SELECT jsonb_build_object(
        'profile_id', t.profile_version_id, 'job_version_id', t.job_version_id,
        'release_id', t.release_id, 'as_of_date', t.as_of_date, 'eval_key', t.logical_key,
        'requirements', v.requirement_snapshot,
        'evidence', coalesce((
            SELECT jsonb_agg(jsonb_build_object(
                'local_id', e.local_id, 'canonical_text', e.canonical_text, 'section_id', e.section_id,
                'seq_no', e.seq_no, 'kind', e.kind
            ) ORDER BY e.seq_no, e.local_id)
            FROM matching.evidence e WHERE e.profile_version_id = t.profile_version_id
        ), '[]'::jsonb)
    )
    FROM matching.task t
    JOIN matching.job_version v ON v.id = t.job_version_id
    WHERE t.id = target_task AND t.lease_token = token AND t.state = 'LEASED'
      AND t.lease_until > clock_timestamp()
      AND matching.eligible_evaluation(t.profile_version_id, t.job_version_id, t.release_id,
          t.candidate_generation, t.job_generation, 'evaluate');
$$;

CREATE FUNCTION matching.ensure_result_completed()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM matching.task t
        WHERE t.result_id = NEW.id AND t.logical_key = NEW.eval_key AND t.state = 'SUCCEEDED'
          AND t.profile_version_id = NEW.profile_version_id AND t.job_version_id = NEW.job_version_id
          AND t.release_id = NEW.release_id AND t.candidate_generation = NEW.candidate_generation
          AND t.job_generation = NEW.job_generation AND t.as_of_date = NEW.as_of_date
    ) THEN
        RAISE EXCEPTION 'result requires a fenced successful evaluation task' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER result_requires_successful_task AFTER INSERT ON matching.match_result
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION matching.ensure_result_completed();
CREATE TRIGGER immutable_result BEFORE UPDATE ON matching.match_result
FOR EACH ROW EXECUTE FUNCTION matching.immutable_version();

CREATE FUNCTION matching.valid_result_evidence(data jsonb, profile uuid, target_version uuid)
RETURNS boolean LANGUAGE plpgsql SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE proposal jsonb;
DECLARE cited_id jsonb;
DECLARE seen_requirements text[] := '{}';
DECLARE approved_ids text[];
BEGIN
    IF jsonb_typeof(data) IS DISTINCT FROM 'object' OR octet_length(data::text) > 65536
       OR (data - ARRAY['requirements','unknown_items','unknown_mandatory','evidence_coverage']) <> '{}'
       OR jsonb_typeof(data->'requirements') IS DISTINCT FROM 'array'
       OR jsonb_array_length(data->'requirements') > 100 THEN
        RETURN false;
    END IF;
    WITH RECURSIVE approved(node) AS (
        SELECT root.value FROM matching.job_version j
        CROSS JOIN LATERAL jsonb_array_elements(j.requirement_snapshot->'roots') AS root
        WHERE j.id = target_version
        UNION ALL
        SELECT child.value FROM approved a
        CROSS JOIN LATERAL jsonb_array_elements(a.node->'children') AS child
    )
    SELECT coalesce(array_agg(node->>'id'), '{}'::text[]) INTO approved_ids
    FROM approved WHERE node ? 'id';
    FOR proposal IN SELECT value FROM jsonb_array_elements(data->'requirements')
    LOOP
        IF jsonb_typeof(proposal) IS DISTINCT FROM 'object'
           OR (proposal - ARRAY['id','proposed_state','evidence_ids','reason']) <> '{}'
           OR NOT COALESCE(proposal->>'id' = ANY(approved_ids), false)
           OR proposal->>'id' = ANY(seen_requirements)
           OR NOT COALESCE(proposal->>'proposed_state' IN ('MET','UNMET','UNKNOWN'), false)
           OR (proposal ? 'reason' AND NOT COALESCE(proposal->>'reason' ~ '^[A-Z_]{1,48}$', false))
           OR jsonb_typeof(proposal->'evidence_ids') IS DISTINCT FROM 'array'
           OR jsonb_array_length(proposal->'evidence_ids') > 3
           OR (proposal->>'proposed_state' <> 'UNKNOWN' AND jsonb_array_length(proposal->'evidence_ids') = 0)
           OR jsonb_array_length(proposal->'evidence_ids') <> (
                SELECT count(DISTINCT value) FROM jsonb_array_elements(proposal->'evidence_ids')
           ) THEN
            RETURN false;
        END IF;
        seen_requirements := array_append(seen_requirements, proposal->>'id');
        FOR cited_id IN SELECT value FROM jsonb_array_elements(proposal->'evidence_ids')
        LOOP
            IF jsonb_typeof(cited_id) <> 'string' OR NOT EXISTS (
                SELECT 1 FROM matching.evidence e
                WHERE e.profile_version_id = profile AND e.local_id = cited_id #>> '{}'
            ) THEN
                RETURN false;
            END IF;
        END LOOP;
    END LOOP;
    IF data ? 'unknown_items' AND (
        jsonb_typeof(data->'unknown_items') IS DISTINCT FROM 'array'
        OR EXISTS (
            SELECT 1 FROM jsonb_array_elements(data->'unknown_items') v
            WHERE jsonb_typeof(v.value) <> 'string' OR NOT (v.value #>> '{}') = ANY(approved_ids)
        )
    ) THEN RETURN false; END IF;
    IF data ? 'unknown_mandatory' AND (
        jsonb_typeof(data->'unknown_mandatory') <> 'number'
        OR data->>'unknown_mandatory' !~ '^(100|[0-9]{1,2})$'
    ) THEN RETURN false; END IF;
    IF data ? 'evidence_coverage' AND (
        jsonb_typeof(data->'evidence_coverage') IS DISTINCT FROM 'array'
        OR jsonb_array_length(data->'evidence_coverage') <> 2
        OR EXISTS (
            SELECT 1 FROM jsonb_array_elements(data->'evidence_coverage') v
            WHERE jsonb_typeof(v.value) <> 'number' OR v.value::text !~ '^(100|[0-9]{1,2})$'
        )
    ) THEN RETURN false; END IF;
    RETURN true;
END;
$$;

CREATE FUNCTION matching.complete_task(
    target_task uuid, token uuid, fit_min integer, fit_max integer,
    conditions_min integer, conditions_max integer, result_status text, evidence_data jsonb
)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE work matching.task%ROWTYPE;
DECLARE stored_result uuid;
BEGIN
    SELECT * INTO work FROM matching.task WHERE id = target_task;
    IF NOT FOUND THEN RETURN 'LOST'; END IF;
    PERFORM matching.lock_authority(work.candidate_id, work.job_id, work.profile_version_id);
    SELECT * INTO work FROM matching.task WHERE id = target_task FOR UPDATE;
    IF NOT FOUND OR work.state <> 'LEASED' OR work.lease_token IS DISTINCT FROM token
        OR work.lease_until <= clock_timestamp() THEN
        RETURN 'LOST';
    END IF;
    IF NOT matching.eligible_evaluation(work.profile_version_id, work.job_version_id, work.release_id,
            work.candidate_generation, work.job_generation, 'evaluate')
        OR matching.evaluation_key(work.profile_version_id, work.job_version_id, work.release_id,
            work.as_of_date) IS DISTINCT FROM work.logical_key THEN
        UPDATE matching.task SET state = 'CANCELLED', lease_until = NULL, lease_token = NULL,
            last_error_code = 'OBSOLETE'
        WHERE id = target_task AND lease_until > clock_timestamp();
        IF NOT FOUND THEN RETURN 'LOST'; END IF;
        PERFORM matching.resolve_items(target_task, 'CANCELLED');
        RETURN 'CANCELLED';
    END IF;
    IF NOT matching.valid_result_evidence(evidence_data, work.profile_version_id, work.job_version_id) THEN
        RAISE EXCEPTION 'invalid result evidence' USING ERRCODE = '23514';
    END IF;
    BEGIN
        INSERT INTO matching.match_result (
            eval_key, candidate_id, profile_version_id, job_id, job_version_id, release_id,
            candidate_generation, job_generation, as_of_date, score_min, score_max, condition_min,
            condition_max, status, evidence_json
        ) VALUES (
            work.logical_key, work.candidate_id, work.profile_version_id, work.job_id, work.job_version_id,
            work.release_id, work.candidate_generation, work.job_generation, work.as_of_date,
            fit_min, fit_max, conditions_min, conditions_max, result_status, evidence_data
        ) ON CONFLICT (eval_key) DO NOTHING RETURNING id INTO stored_result;
        IF stored_result IS NULL THEN
            SELECT r.id INTO STRICT stored_result FROM matching.match_result r
            WHERE r.eval_key = work.logical_key AND r.profile_version_id = work.profile_version_id
              AND r.job_version_id = work.job_version_id AND r.release_id = work.release_id
              AND r.candidate_generation = work.candidate_generation AND r.job_generation = work.job_generation
              AND r.as_of_date = work.as_of_date;
        END IF;
        UPDATE matching.task t SET state = 'SUCCEEDED', result_id = stored_result,
            lease_until = NULL, lease_token = NULL, last_error_code = NULL
        WHERE t.id = target_task AND t.state = 'LEASED' AND t.lease_token = token
          AND t.lease_until > clock_timestamp()
          AND matching.eligible_evaluation(t.profile_version_id, t.job_version_id, t.release_id,
              t.candidate_generation, t.job_generation, 'evaluate');
        IF NOT FOUND THEN
            RAISE EXCEPTION 'evaluation fence lost' USING ERRCODE = 'VT001';
        END IF;
        PERFORM matching.resolve_items(target_task, 'SUCCEEDED', stored_result);
    EXCEPTION WHEN SQLSTATE 'VT001' THEN
        -- This subtransaction rolls back the inserted result on lost ownership.
        RETURN 'LOST';
    END;
    RETURN 'SUCCEEDED';
END;
$$;

CREATE FUNCTION matching.fail_task(target_task uuid, token uuid, error_code text, retryable boolean)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE work matching.task%ROWTYPE;
DECLARE next_state text;
BEGIN
    IF error_code IS NULL OR error_code NOT IN ('MODEL_ERROR','DB_UNAVAILABLE','MODEL_TIMEOUT','INTERNAL_ERROR',
            'AUTHORITY_LOST','INVALID_RUBRIC','MODEL_SCHEMA_INVALID')
        OR retryable IS NULL THEN
        RAISE EXCEPTION 'invalid failure classification';
    END IF;
    SELECT * INTO work FROM matching.task WHERE id = target_task;
    IF NOT FOUND THEN RETURN 'LOST'; END IF;
    PERFORM matching.lock_authority(work.candidate_id, work.job_id, work.profile_version_id);
    SELECT * INTO work FROM matching.task WHERE id = target_task FOR UPDATE;
    IF NOT FOUND OR work.state <> 'LEASED' OR work.lease_token IS DISTINCT FROM token
        OR work.lease_until <= clock_timestamp() THEN
        RETURN 'LOST';
    END IF;
    next_state := CASE
        WHEN error_code = 'AUTHORITY_LOST' THEN 'CANCELLED'
        WHEN NOT matching.eligible_evaluation(work.profile_version_id, work.job_version_id, work.release_id,
            work.candidate_generation, work.job_generation, 'evaluate') THEN 'CANCELLED'
        WHEN retryable AND work.attempts < 5 THEN 'RETRY_WAIT'
        ELSE 'DEAD' END;
    UPDATE matching.task SET state = next_state, lease_token = NULL, lease_until = NULL,
        last_error_code = CASE WHEN next_state = 'CANCELLED' THEN 'OBSOLETE' ELSE error_code END,
        next_run_at = clock_timestamp() + make_interval(secs => CASE WHEN next_state = 'RETRY_WAIT'
            THEN (ARRAY[30,120,600,1800])[work.attempts] + random() * 5 ELSE 0 END)
    WHERE id = target_task AND lease_until > clock_timestamp();
    IF NOT FOUND THEN RETURN 'LOST'; END IF;
    IF next_state <> 'RETRY_WAIT' THEN
        PERFORM matching.resolve_items(target_task,
            CASE WHEN next_state = 'DEAD' AND error_code IN
                ('MODEL_ERROR','MODEL_TIMEOUT','INVALID_RUBRIC','MODEL_SCHEMA_INVALID')
                THEN 'TECH_ERROR' ELSE next_state END);
    END IF;
    RETURN next_state;
END;
$$;

-- Each sweep call resolves one task in one short transaction. It takes no
-- authority locks after the task lock and never publishes a result.
CREATE FUNCTION matching.sweep_task()
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, matching, pg_temp AS $$
DECLARE work matching.task%ROWTYPE;
DECLARE terminal text;
BEGIN
    SELECT * INTO work FROM matching.task t
    WHERE t.state IN ('PENDING','RETRY_WAIT','LEASED') AND (
        (t.attempts >= 5 AND (t.state <> 'LEASED' OR t.lease_until <= clock_timestamp()))
        OR NOT matching.eligible_evaluation(t.profile_version_id, t.job_version_id, t.release_id,
            t.candidate_generation, t.job_generation, 'evaluate')
    )
    ORDER BY t.created_at, t.id FOR UPDATE SKIP LOCKED LIMIT 1;
    IF NOT FOUND THEN RETURN false; END IF;
    terminal := CASE WHEN NOT matching.eligible_evaluation(
        work.profile_version_id, work.job_version_id, work.release_id,
        work.candidate_generation, work.job_generation, 'evaluate'
    ) THEN 'CANCELLED' ELSE 'DEAD' END;
    UPDATE matching.task SET state = terminal, lease_token = NULL, lease_until = NULL,
        last_error_code = CASE WHEN terminal = 'CANCELLED' THEN 'OBSOLETE' ELSE 'LEASE_EXHAUSTED' END
    WHERE id = work.id;
    PERFORM matching.resolve_items(work.id, terminal);
    RETURN true;
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'matching_eval_worker') THEN
        CREATE ROLE matching_eval_worker NOLOGIN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'matching_dispatcher') THEN
        CREATE ROLE matching_dispatcher NOLOGIN;
    END IF;
END;
$$;
REVOKE EXECUTE ON ALL FUNCTIONS IN SCHEMA matching FROM PUBLIC;
GRANT USAGE ON SCHEMA matching TO matching_eval_worker, matching_dispatcher;
GRANT EXECUTE ON FUNCTION matching.claim_task(integer), matching.heartbeat(uuid, uuid),
    matching.task_input(uuid, uuid), matching.complete_task(uuid, uuid, integer, integer, integer, integer, text, jsonb),
    matching.fail_task(uuid, uuid, text, boolean), matching.sweep_task() TO matching_eval_worker;
GRANT EXECUTE ON FUNCTION matching.open_run(text, text, uuid, uuid),
    matching.subscribe(uuid, uuid, uuid, date, smallint, jsonb, text), matching.seal_run(uuid)
    TO matching_dispatcher;

COMMIT;
