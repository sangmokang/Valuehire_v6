BEGIN;

ALTER TABLE matching.revocation ADD COLUMN derivative_purged_at timestamptz;
ALTER TABLE matching.run_item DROP CONSTRAINT run_item_result_matches_terminal;
ALTER TABLE matching.run_item ADD COLUMN purged_at timestamptz;
ALTER TABLE matching.run_item ADD CONSTRAINT run_item_result_matches_terminal CHECK (
    (purged_at IS NULL AND (result_id IS NOT NULL) = COALESCE(terminal_state = 'SUCCEEDED', false))
    OR (purged_at IS NOT NULL AND task_id IS NULL AND result_id IS NULL
        AND terminal_state IS NOT NULL AND stage_ranks = '{}' AND reason_code IS NULL)
);
CREATE INDEX profile_source_record ON matching.profile_source (source_record_id, profile_version_id);
CREATE INDEX task_profile ON matching.task (profile_version_id, id);
CREATE INDEX result_profile ON matching.match_result (profile_version_id, id);
CREATE INDEX run_item_result ON matching.run_item (result_id) WHERE result_id IS NOT NULL;

-- A late terminal event still records the final run outcome. Its notification
-- stays cancelled when any participant was purged earlier in the run.
CREATE FUNCTION matching.cancel_purged_run_notice()
RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.event_type = 'RUN_TERMINAL' AND NEW.run_id IS NOT NULL AND EXISTS (
        SELECT 1 FROM matching.run_item i WHERE i.run_id = NEW.run_id AND i.purged_at IS NOT NULL
    ) THEN
        NEW.state := 'CANCELLED';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER cancel_purged_run_notice BEFORE INSERT ON matching.outbox
FOR EACH ROW EXECUTE FUNCTION matching.cancel_purged_run_notice();

CREATE FUNCTION matching.purge_revoked_profile(request_id uuid)
RETURNS text LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
DECLARE event matching.revocation%ROWTYPE;
DECLARE profile uuid;
DECLARE candidate uuid;
DECLARE affected_run uuid;
DECLARE run_ids uuid[];
DECLARE task_ids uuid[];
DECLARE result_ids uuid[];
BEGIN
    IF NOT starts_with(current_database(), 'vc_talent_synthetic')
        AND current_database() <> 'vc_talent_storage_test' THEN
        RAISE EXCEPTION 'purge requires an isolated synthetic database';
    END IF;
    -- Restore may have serving disabled. A verified applied journal checkpoint
    -- is still required. Engine state serializes replay and authority changes.
    PERFORM 1 FROM matching.engine_state s WHERE s.singleton AND s.journal_sequence > 0
      AND s.journal_verified_at > clock_timestamp() - interval '5 minutes' FOR UPDATE;
    IF NOT FOUND THEN RETURN 'JOURNAL_UNVERIFIED'; END IF;
    SELECT v.* INTO event FROM matching.revocation v
    JOIN matching.revocation_event e ON e.journal_id = v.journal_id
    WHERE v.journal_id = request_id AND v.operation = 'REVOKE'
      AND v.effective_at <= clock_timestamp() FOR UPDATE OF v;
    IF NOT FOUND THEN RETURN 'REQUEST_UNAVAILABLE'; END IF;
    IF event.purge_state = 'EXEMPT' THEN RETURN 'RETENTION_EXEMPT'; END IF;

    SELECT p.id, p.candidate_id INTO profile, candidate
    FROM matching.profile_version p
    WHERE EXISTS (
        SELECT 1 FROM matching.profile_source ps
        JOIN matching.source_record sr ON sr.id = ps.source_record_id
        JOIN matching.processing_grant g ON g.id = ps.grant_id
        WHERE ps.profile_version_id = p.id AND sr.subject_hmac = event.subject_hmac
          AND sr.identity_key_version = event.identity_key_version
          AND (event.scope = 'subject' OR event.scope = 'source:' || sr.source)
          AND g.valid_from <= event.effective_at
    )
    ORDER BY p.id LIMIT 1;
    IF NOT FOUND THEN
        UPDATE matching.revocation SET derivative_purged_at = coalesce(derivative_purged_at, clock_timestamp())
        WHERE journal_id = request_id;
        RETURN 'COMPLETE';
    END IF;
    PERFORM 1 FROM matching.candidate_ref c WHERE c.id = candidate FOR UPDATE;
    IF matching.eligible_profile(profile, 'search') OR matching.eligible_profile(profile, 'review')
       OR matching.eligible_profile(profile, 'evaluate') THEN
        RETURN 'ACTIVE_PROFILE';
    END IF;
    PERFORM j.id FROM matching.job_ref j WHERE EXISTS (
        SELECT 1 FROM matching.task t WHERE t.job_id = j.id AND t.profile_version_id = profile
    ) ORDER BY j.id FOR SHARE;
    SELECT coalesce(array_agg(locked.id), '{}'::uuid[]) INTO task_ids FROM (
        SELECT t.id FROM matching.task t WHERE t.profile_version_id = profile ORDER BY t.id FOR UPDATE
    ) locked;
    SELECT coalesce(array_agg(r.id), '{}'::uuid[]) INTO result_ids
        FROM matching.match_result r WHERE r.profile_version_id = profile;
    SELECT coalesce(array_agg(DISTINCT i.run_id ORDER BY i.run_id), '{}'::uuid[]) INTO run_ids
      FROM matching.run_item i WHERE i.task_id = ANY(task_ids) OR i.result_id = ANY(result_ids);
    PERFORM r.id FROM matching.job_run r WHERE r.id = ANY(run_ids) ORDER BY r.id FOR UPDATE;

    -- Move associations to anonymous terminal counters before removing the
    -- versioned rows. Existing completed runs retain their historical counts.
    UPDATE matching.run_item i SET task_id = NULL, result_id = NULL, reason_code = NULL,
        stage_ranks = '{}', logical_key = encode(extensions.gen_random_bytes(32), 'hex'),
        terminal_state = coalesce(i.terminal_state, 'CANCELLED'), purged_at = clock_timestamp()
    WHERE i.task_id = ANY(task_ids) OR i.result_id = ANY(result_ids);
    UPDATE matching.outbox o SET
        state = CASE WHEN o.started_at IS NULL THEN 'CANCELLED' ELSE 'DELIVERY_UNKNOWN' END,
        lease_token = NULL, lease_until = NULL, started_at = NULL
    WHERE o.run_id = ANY(run_ids) AND o.state IN ('PENDING','RETRY_WAIT','LEASED');
    FOREACH affected_run IN ARRAY run_ids
    LOOP
        PERFORM matching.finalize_run(affected_run);
    END LOOP;
    DELETE FROM matching.task_replay_approval a
      USING matching.task t WHERE t.id = ANY(task_ids) AND a.logical_key = t.logical_key;
    DELETE FROM matching.task t WHERE t.id = ANY(task_ids);
    UPDATE matching.audit a SET entity_id = NULL WHERE a.entity_id IN (
        SELECT review.id FROM matching.review WHERE review.result_id = ANY(result_ids)
    );
    DELETE FROM matching.match_result r WHERE r.id = ANY(result_ids);
    UPDATE matching.candidate_ref c SET current_profile_version_id = NULL, generation = generation + 1,
        updated_at = clock_timestamp()
    WHERE c.id = candidate AND c.current_profile_version_id = profile;
    DELETE FROM matching.profile_version p WHERE p.id = profile;
    UPDATE matching.revocation SET derivative_purged_at = NULL WHERE journal_id = request_id;
    RETURN 'PURGED_PROFILE';
END;
$$;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'matching_purge_worker') THEN
        CREATE ROLE matching_purge_worker NOLOGIN NOSUPERUSER NOBYPASSRLS;
    END IF;
END;
$$;
REVOKE EXECUTE ON FUNCTION matching.purge_revoked_profile(uuid), matching.cancel_purged_run_notice()
FROM PUBLIC;
GRANT USAGE ON SCHEMA matching TO matching_purge_worker;
GRANT EXECUTE ON FUNCTION matching.purge_revoked_profile(uuid) TO matching_purge_worker;

COMMIT;
