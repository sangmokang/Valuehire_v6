BEGIN;

DO $roles$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'matching_review_backend') THEN
        CREATE ROLE matching_review_backend NOLOGIN NOSUPERUSER NOBYPASSRLS;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'matching_outbox_worker') THEN
        CREATE ROLE matching_outbox_worker NOLOGIN NOSUPERUSER NOBYPASSRLS;
    END IF;
END;
$roles$;

CREATE TABLE matching.reviewer_assignment (
    reviewer_id uuid NOT NULL,
    job_version_id uuid NOT NULL REFERENCES matching.job_version ON DELETE CASCADE,
    assigned_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (reviewer_id, job_version_id)
);

ALTER TABLE matching.review
    ADD COLUMN adjustment smallint NOT NULL DEFAULT 0 CHECK (adjustment BETWEEN -5 AND 5),
    ADD COLUMN rationale text NOT NULL DEFAULT '' CHECK (length(rationale) <= 300),
    ADD CHECK (verdict IN ('ADVANCE_REVIEW','FOLLOW_UP','CONFIRM_KO','REPROCESS')),
    ADD CHECK (reason_code IN (
        'EVIDENCE_VERIFIED','MISSING_DATA','CONFLICTING_EVIDENCE','RUBRIC_CORRECTION'
    )),
    ADD CHECK (adjustment = 0 OR (approved_override AND reason_code = 'RUBRIC_CORRECTION')),
    ADD CHECK ((adjustment = 0 AND verdict <> 'CONFIRM_KO') OR length(btrim(rationale)) > 0);

ALTER TABLE matching.outbox
    ADD COLUMN started_at timestamptz,
    ADD CHECK (started_at IS NULL OR state = 'LEASED');
CREATE INDEX outbox_due ON matching.outbox (next_run_at, id)
    WHERE state IN ('PENDING','RETRY_WAIT','LEASED');
CREATE INDEX review_result_date ON matching.review (result_id, reviewed_at DESC);

CREATE FUNCTION matching.review_results(actor uuid, start_at integer, discovery boolean)
RETURNS TABLE (
    id uuid, candidate_id uuid, job_version_id uuid, status text,
    score_min integer, score_max integer, condition_min integer, condition_max integer
)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT r.id, r.candidate_id, r.job_version_id, r.status, r.score_min, r.score_max,
           r.condition_min, r.condition_max
      FROM matching.live_results r
      JOIN matching.reviewer_assignment a ON a.job_version_id = r.job_version_id
      JOIN matching.profile_version p ON p.id = r.profile_version_id
     WHERE a.reviewer_id = actor
       AND start_at BETWEEN 0 AND 30000
       AND (discovery OR r.status NOT IN ('BELOW_REVIEW_THRESHOLD'))
     ORDER BY CASE WHEN discovery THEN 0 ELSE CASE r.status
                  WHEN 'REVIEW_READY' THEN 1 WHEN 'HOLD' THEN 2 WHEN 'REVIEW_REQUIRED' THEN 3
                  WHEN 'KO_PROPOSED' THEN 4 ELSE 5 END
              END,
              CASE WHEN discovery THEN r.score_max ELSE r.score_min END DESC,
              CASE WHEN discovery THEN r.evidence_json -> 'evidence_coverage' -> 0 END DESC NULLS LAST,
              CASE WHEN NOT discovery THEN r.evidence_json -> 'unknown_mandatory' END ASC NULLS LAST,
              CASE WHEN discovery THEN p.observed_at ELSE r.created_at END DESC,
              r.id
     LIMIT 30 OFFSET greatest(start_at, 0);
$$;

CREATE FUNCTION matching.review_jobs(actor uuid)
RETURNS TABLE (job_version_id uuid, version bigint)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT v.id, v.version
    FROM matching.reviewer_assignment a
    JOIN matching.job_version v ON v.id = a.job_version_id
    WHERE a.reviewer_id = actor AND matching.eligible_job(v.id)
    ORDER BY a.assigned_at DESC, v.id
    LIMIT 100;
$$;

CREATE FUNCTION matching.discover_profiles(actor uuid, job_version uuid, search_text text, start_at integer)
RETURNS TABLE (profile_version_id uuid, candidate_id uuid, quality text, observed_at timestamptz)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT p.id, p.candidate_id, p.quality, p.observed_at
    FROM matching.candidate_ref c
    JOIN matching.profile_version p ON p.id = c.current_profile_version_id
    WHERE start_at BETWEEN 0 AND 30000
      AND (search_text = '' OR length(search_text) BETWEEN 2 AND 64)
      AND EXISTS (
          SELECT 1 FROM matching.reviewer_assignment a
          WHERE a.reviewer_id = actor AND a.job_version_id = job_version
            AND matching.eligible_job(a.job_version_id)
      )
      AND matching.eligible_profile(p.id, 'search')
      AND matching.eligible_profile(p.id, 'review')
      AND NOT EXISTS (
          SELECT 1 FROM matching.live_results r
          WHERE r.job_version_id = job_version AND r.profile_version_id = p.id
      )
      AND (
          search_text = '' OR EXISTS (
              SELECT 1 FROM matching.evidence e
              WHERE e.profile_version_id = p.id
                AND strpos(lower(e.canonical_text), lower(search_text)) > 0
          )
      )
    ORDER BY (p.quality = 'BASIC') DESC, p.observed_at DESC, p.id
    LIMIT 30 OFFSET greatest(start_at, 0);
$$;

CREATE FUNCTION matching.review_result(actor uuid, result uuid)
RETURNS jsonb LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    SELECT jsonb_build_object(
        'id', r.id, 'candidate_id', r.candidate_id, 'profile_version_id', r.profile_version_id,
        'job_version_id', r.job_version_id, 'release_id', r.release_id, 'as_of_date', r.as_of_date,
        'status', r.status, 'score_min', r.score_min, 'score_max', r.score_max,
        'condition_min', r.condition_min, 'condition_max', r.condition_max,
        'rubric', v.requirement_snapshot, 'evidence_json', r.evidence_json,
        'freshness', coalesce((
            SELECT jsonb_agg(jsonb_build_object('source', s.source,
                       'last_poll_success', s.last_poll_success,
                       'last_id_snapshot_success', s.last_id_snapshot_success,
                       'last_content_snapshot_success', s.last_content_snapshot_success)
                   ORDER BY s.source)
            FROM matching.source_state s
            WHERE EXISTS (
                SELECT 1 FROM matching.profile_source ps
                JOIN matching.source_record sr ON sr.id = ps.source_record_id
                WHERE ps.profile_version_id = r.profile_version_id AND sr.source = s.source
            )
        ), '[]'::jsonb),
        'segments', coalesce((
            WITH cited AS MATERIALIZED (
                SELECT c.local_id, c.source_record_id, c.section_id, c.seq_no
                FROM jsonb_path_query(r.evidence_json, '$.requirements[*].evidence_ids[*]') cite(id)
                JOIN matching.evidence c ON to_jsonb(c.local_id) = cite.id
                    AND c.profile_version_id = r.profile_version_id
            )
            SELECT jsonb_agg(jsonb_build_object('local_id', e.local_id,
                       'section_id', e.section_id, 'canonical_text', e.canonical_text,
                       'page', e.page, 'block', e.block, 'raw_start', e.raw_start, 'raw_end', e.raw_end)
                   ORDER BY e.seq_no, e.local_id)
            FROM (
                SELECT e.*
                FROM matching.evidence e
                WHERE e.profile_version_id = r.profile_version_id
                ORDER BY CASE WHEN EXISTS (SELECT 1 FROM cited c WHERE c.local_id = e.local_id) THEN 0
                    WHEN EXISTS (
                        SELECT 1 FROM cited c
                        WHERE c.source_record_id = e.source_record_id AND c.section_id = e.section_id
                          AND abs(c.seq_no::bigint - e.seq_no) <= 1
                    ) THEN 1
                    WHEN e.kind = 'TIMELINE' AND EXISTS (
                        SELECT 1 FROM cited c
                        WHERE c.source_record_id = e.source_record_id AND c.section_id = e.section_id
                    ) THEN 2 ELSE 3 END, e.seq_no, e.local_id
                LIMIT 200
            ) e
        ), '[]'::jsonb),
        'reviews', coalesce((
            SELECT jsonb_agg(jsonb_build_object('verdict', f.verdict, 'reason_code', f.reason_code,
                       'adjustment', f.adjustment, 'rationale', f.rationale,
                       'reviewed_at', f.reviewed_at)
                   ORDER BY f.reviewed_at DESC)
            FROM (
                SELECT f.* FROM matching.review f
                WHERE f.result_id = r.id AND f.reviewer_id = actor::text
                ORDER BY f.reviewed_at DESC LIMIT 30
            ) f
        ), '[]'::jsonb)
    )
    FROM matching.live_results r
    JOIN matching.job_version v ON v.id = r.job_version_id
    JOIN matching.reviewer_assignment a ON a.job_version_id = r.job_version_id
    WHERE r.id = result AND a.reviewer_id = actor;
$$;

CREATE FUNCTION matching.record_review(
    actor uuid, result uuid, decision text, reason text, correction integer, rationale_text text
)
RETURNS uuid LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE
    current_result matching.match_result%ROWTYPE;
    review_id uuid;
BEGIN
    SELECT r.* INTO current_result FROM matching.match_result r
    JOIN matching.reviewer_assignment a ON a.job_version_id = r.job_version_id
    WHERE r.id = result AND a.reviewer_id = actor;
    IF NOT FOUND THEN
        RETURN NULL;
    END IF;
    PERFORM matching.lock_authority(
        current_result.candidate_id, current_result.job_id, current_result.profile_version_id
    );
    PERFORM 1 FROM matching.reviewer_assignment a
    WHERE a.job_version_id = current_result.job_version_id AND a.reviewer_id = actor FOR SHARE;
    IF NOT FOUND OR NOT EXISTS (SELECT 1 FROM matching.live_results r WHERE r.id = result) THEN
        RETURN NULL;
    END IF;
    IF decision = 'CONFIRM_KO' AND current_result.status <> 'KO_PROPOSED' THEN
        RETURN NULL;
    END IF;
    INSERT INTO matching.review(result_id, reviewer_id, verdict, reason_code,
        approved_override, adjustment, rationale)
    VALUES (result, actor::text, decision, reason, correction <> 0, correction, btrim(rationale_text))
    RETURNING id INTO review_id;
    INSERT INTO matching.audit(actor_id, action, entity_id, minimal_metadata)
    VALUES (actor::text, 'REVIEW_RECORDED', review_id,
        jsonb_build_object('reason_code', reason, 'manual_adjustment', correction <> 0));
    RETURN review_id;
END;
$$;

CREATE FUNCTION matching.notice_eligible(target matching.outbox)
RETURNS boolean LANGUAGE sql SET search_path = pg_catalog, pg_temp AS $$
    SELECT CASE
       WHEN target.result_id IS NOT NULL AND target.event_type = 'MATCH_REVIEW'
           THEN EXISTS (
               SELECT 1 FROM matching.match_result r WHERE r.id = target.result_id
               AND matching.eligible_evaluation(r.profile_version_id, r.job_version_id, r.release_id,
                   r.candidate_generation, r.job_generation, 'notify')
           )
       WHEN target.run_id IS NOT NULL AND target.event_type = 'RUN_TERMINAL'
           THEN EXISTS (
               SELECT 1 FROM matching.job_run run
               JOIN matching.engine_state es ON es.singleton AND es.journal_healthy
                    AND es.active_release_id = run.release_id
                    AND es.journal_verified_at > clock_timestamp() - interval '5 minutes'
               JOIN matching.engine_release er ON er.id = run.release_id AND er.state = 'APPROVED'
               WHERE run.id = target.run_id AND run.finished_at IS NOT NULL
                 AND (matching.eligible_job(run.job_version_id)
                    OR (run.trigger = 'REVERSE' AND EXISTS (
                        SELECT 1 FROM matching.run_item ri
                        WHERE ri.run_id = run.id AND ri.result_id IS NOT NULL
                    )))
                 AND NOT EXISTS (
                    SELECT 1 FROM matching.run_item ri
                    JOIN matching.match_result r ON ri.result_id = r.id
                    WHERE ri.run_id = run.id
                      AND NOT matching.eligible_evaluation(
                          r.profile_version_id, r.job_version_id, r.release_id,
                          r.candidate_generation, r.job_generation, 'notify'
                      )
                 )
           )
       ELSE false
    END;
$$;

CREATE FUNCTION matching.claim_notice(lease_seconds integer)
RETURNS TABLE(event_id uuid, result_id uuid, run_id uuid, token uuid)
LANGUAGE sql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
    WITH due AS (
        SELECT o.id FROM matching.outbox o
        JOIN matching.engine_state es ON es.singleton AND es.notifications_enabled
        WHERE lease_seconds BETWEEN 5 AND 120 AND o.state IN ('PENDING','RETRY_WAIT')
          AND o.next_run_at <= clock_timestamp() AND o.attempts < 5
          AND matching.notice_eligible(o)
        ORDER BY o.next_run_at, o.id LIMIT 1 FOR UPDATE OF o SKIP LOCKED
    )
    UPDATE matching.outbox o SET state = 'LEASED', attempts = o.attempts + 1,
        lease_token = gen_random_uuid(), lease_until = clock_timestamp() + make_interval(secs => lease_seconds)
    FROM due WHERE due.id = o.id
    RETURNING o.id, o.result_id, o.run_id, o.lease_token;
$$;

CREATE FUNCTION matching.begin_notice(event uuid, token uuid)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    UPDATE matching.outbox o SET started_at = clock_timestamp()
    WHERE o.id = event AND o.state = 'LEASED' AND o.started_at IS NULL
      AND o.lease_token = token AND o.lease_until > clock_timestamp()
      AND EXISTS (SELECT 1 FROM matching.engine_state es WHERE es.singleton AND es.notifications_enabled)
      AND matching.notice_eligible(o);
    IF FOUND THEN
        RETURN true;
    END IF;
    UPDATE matching.outbox o SET state = 'CANCELLED', lease_token = NULL, lease_until = NULL
    WHERE o.id = event AND o.state = 'LEASED' AND o.started_at IS NULL
      AND o.lease_token = token AND o.lease_until > clock_timestamp()
      AND (NOT matching.notice_eligible(o) OR NOT EXISTS (
          SELECT 1 FROM matching.engine_state es WHERE es.singleton AND es.notifications_enabled
      ));
    RETURN false;
END;
$$;

CREATE FUNCTION matching.finish_notice(event uuid, token uuid, outcome text)
RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    UPDATE matching.outbox o SET state = outcome, lease_token = NULL, lease_until = NULL,
        started_at = NULL
    WHERE o.id = event AND o.state = 'LEASED' AND o.started_at IS NOT NULL
      AND o.lease_token = token AND o.lease_until > clock_timestamp()
      AND outcome IN ('DELIVERED','DELIVERY_UNKNOWN');
    RETURN FOUND;
END;
$$;

CREATE FUNCTION matching.sweep_notices()
RETURNS integer LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE swept integer;
BEGIN
    UPDATE matching.outbox o SET state = CASE
        WHEN o.started_at IS NOT NULL THEN 'DELIVERY_UNKNOWN'
        WHEN NOT matching.notice_eligible(o) THEN 'CANCELLED'
        WHEN o.attempts >= 5 THEN 'DEAD'
        ELSE 'RETRY_WAIT'
    END, lease_token = NULL, lease_until = NULL, started_at = NULL,
        next_run_at = clock_timestamp() + interval '30 seconds'
    WHERE (o.state = 'LEASED' AND o.lease_until <= clock_timestamp())
       OR (o.state IN ('PENDING','RETRY_WAIT') AND NOT matching.notice_eligible(o));
    GET DIAGNOSTICS swept = ROW_COUNT;
    RETURN swept;
END;
$$;

REVOKE ALL ON TABLE matching.reviewer_assignment, matching.review, matching.outbox FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION matching.notice_eligible(matching.outbox) FROM PUBLIC;
REVOKE EXECUTE ON FUNCTION matching.review_results(uuid,integer,boolean),
    matching.review_jobs(uuid), matching.discover_profiles(uuid,uuid,text,integer),
    matching.review_result(uuid,uuid), matching.record_review(uuid,uuid,text,text,integer,text),
    matching.claim_notice(integer), matching.begin_notice(uuid,uuid),
    matching.finish_notice(uuid,uuid,text), matching.sweep_notices() FROM PUBLIC;
GRANT USAGE ON SCHEMA matching TO matching_review_backend, matching_outbox_worker;
GRANT EXECUTE ON FUNCTION matching.review_results(uuid,integer,boolean),
    matching.review_jobs(uuid), matching.discover_profiles(uuid,uuid,text,integer),
    matching.review_result(uuid,uuid), matching.record_review(uuid,uuid,text,text,integer,text)
    TO matching_review_backend;
GRANT EXECUTE ON FUNCTION matching.claim_notice(integer), matching.begin_notice(uuid,uuid),
    matching.finish_notice(uuid,uuid,text), matching.sweep_notices() TO matching_outbox_worker;

COMMIT;
