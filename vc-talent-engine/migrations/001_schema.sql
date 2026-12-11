BEGIN;

CREATE SCHEMA extensions;
CREATE EXTENSION vector WITH SCHEMA extensions;
CREATE EXTENSION pgcrypto WITH SCHEMA extensions;
CREATE SCHEMA matching;
REVOKE ALL ON SCHEMA matching FROM PUBLIC;
ALTER DEFAULT PRIVILEGES IN SCHEMA matching REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;

CREATE TABLE matching.engine_release (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    manifest_digest text UNIQUE NOT NULL CHECK (manifest_digest ~ '^[0-9a-f]{64}$'),
    manifest jsonb NOT NULL CHECK (jsonb_typeof(manifest) = 'object'),
    state text NOT NULL CHECK (state IN ('DRAFT', 'APPROVED', 'RETIRED')),
    approved_at timestamptz,
    CHECK ((state = 'DRAFT') = (approved_at IS NULL))
);
CREATE TABLE matching.engine_state (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    active_release_id uuid REFERENCES matching.engine_release,
    journal_healthy boolean NOT NULL DEFAULT false,
    journal_verified_at timestamptz,
    notifications_enabled boolean NOT NULL DEFAULT false
);
INSERT INTO matching.engine_state DEFAULT VALUES;

CREATE TABLE matching.source_state (
    source text PRIMARY KEY,
    scope_hash text NOT NULL,
    source_epoch bigint NOT NULL DEFAULT 1 CHECK (source_epoch > 0),
    health text NOT NULL DEFAULT 'BLOCKED' CHECK (health IN ('HEALTHY', 'DEGRADED', 'BLOCKED')),
    poll_trusted boolean NOT NULL DEFAULT false,
    last_poll_success timestamptz,
    last_id_snapshot_success timestamptz,
    last_content_snapshot_success timestamptz,
    watermark_ts timestamptz,
    watermark_id text,
    CHECK ((watermark_ts IS NULL) = (watermark_id IS NULL))
);
CREATE TABLE matching.candidate_ref (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    active boolean NOT NULL DEFAULT false,
    processing_allowed boolean NOT NULL DEFAULT false,
    processing_expires_at timestamptz,
    generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
    current_profile_version_id uuid,
    tombstoned_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE matching.source_record (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source text NOT NULL REFERENCES matching.source_state,
    source_ref text NOT NULL,
    subject_hmac text NOT NULL CHECK (subject_hmac ~ '^[0-9a-f]{64}$'),
    identity_key_version text NOT NULL DEFAULT 'v1',
    candidate_id uuid NOT NULL REFERENCES matching.candidate_ref,
    current_hash text NOT NULL,
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    last_seen_snapshot uuid,
    revoked_at timestamptz,
    UNIQUE (source, source_ref),
    UNIQUE (id, candidate_id)
);
CREATE INDEX source_record_subject ON matching.source_record (subject_hmac, identity_key_version);
CREATE TABLE matching.processing_grant (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source_record_id uuid NOT NULL REFERENCES matching.source_record,
    purpose text NOT NULL,
    allowed_ops text[] NOT NULL CHECK (cardinality(allowed_ops) > 0 AND
        allowed_ops <@ ARRAY['parse','embed','search','evaluate','review','notify']::text[] AND
        array_position(allowed_ops, NULL::text) IS NULL),
    legal_basis_ref text NOT NULL CHECK (length(legal_basis_ref) > 0),
    verified_by text NOT NULL CHECK (length(verified_by) > 0),
    valid_from timestamptz NOT NULL,
    valid_to timestamptz NOT NULL CHECK (valid_to > valid_from),
    retention_until timestamptz NOT NULL CHECK (retention_until > valid_from),
    revoked_at timestamptz,
    version bigint NOT NULL CHECK (version > 0),
    UNIQUE (id, source_record_id),
    UNIQUE (source_record_id, purpose, version)
);
CREATE TABLE matching.profile_version (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    candidate_id uuid NOT NULL REFERENCES matching.candidate_ref,
    content_hash text NOT NULL,
    parser_version text NOT NULL,
    preprocess_version text NOT NULL,
    grant_fingerprint text NOT NULL,
    quality text NOT NULL DEFAULT 'DETAIL' CHECK (quality IN ('DETAIL', 'BASIC', 'PARSE_REVIEW')),
    observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (id, candidate_id),
    UNIQUE (candidate_id, content_hash, parser_version, preprocess_version, grant_fingerprint)
);
ALTER TABLE matching.candidate_ref ADD FOREIGN KEY
    (current_profile_version_id, id) REFERENCES matching.profile_version (id, candidate_id);
CREATE TABLE matching.profile_source (
    profile_version_id uuid NOT NULL,
    candidate_id uuid NOT NULL,
    source_record_id uuid NOT NULL,
    grant_id uuid NOT NULL,
    source_content_hash text NOT NULL,
    PRIMARY KEY (profile_version_id, source_record_id, grant_id),
    UNIQUE (profile_version_id, source_record_id),
    FOREIGN KEY (profile_version_id, candidate_id)
        REFERENCES matching.profile_version (id, candidate_id) ON DELETE CASCADE,
    FOREIGN KEY (source_record_id, candidate_id) REFERENCES matching.source_record (id, candidate_id),
    FOREIGN KEY (grant_id, source_record_id) REFERENCES matching.processing_grant (id, source_record_id)
);
CREATE TABLE matching.evidence (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_version_id uuid NOT NULL,
    source_record_id uuid NOT NULL,
    local_id text NOT NULL CHECK (local_id ~ '^e[1-9][0-9]*$'),
    section_id text NOT NULL,
    seq_no integer NOT NULL CHECK (seq_no >= 0),
    kind text NOT NULL CHECK (kind IN ('TIMELINE','BULLET','SKILL','EDU','OTHER')),
    canonical_text text NOT NULL CHECK (length(canonical_text) > 0),
    page integer CHECK (page > 0),
    block integer CHECK (block >= 0),
    raw_start integer NOT NULL CHECK (raw_start >= 0),
    raw_end integer NOT NULL CHECK (raw_end > raw_start),
    UNIQUE (profile_version_id, local_id),
    FOREIGN KEY (profile_version_id, source_record_id)
        REFERENCES matching.profile_source (profile_version_id, source_record_id) ON DELETE CASCADE
);
CREATE TABLE matching.structured_profile (
    profile_version_id uuid NOT NULL REFERENCES matching.profile_version ON DELETE CASCADE,
    structure_digest text NOT NULL,
    career_spans_json jsonb NOT NULL CHECK (jsonb_typeof(career_spans_json) = 'array'),
    quality_flags text[] NOT NULL DEFAULT '{}',
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (profile_version_id, structure_digest)
);
CREATE TABLE matching.job_ref (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    active boolean NOT NULL DEFAULT false,
    generation bigint NOT NULL DEFAULT 1 CHECK (generation > 0),
    current_job_version_id uuid,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE matching.job_version (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    job_id uuid NOT NULL REFERENCES matching.job_ref,
    version bigint NOT NULL CHECK (version > 0),
    jd_hash text NOT NULL,
    rubric_hash text NOT NULL,
    approved_by text,
    approved_at timestamptz,
    requirement_snapshot jsonb NOT NULL CHECK (jsonb_typeof(requirement_snapshot) = 'object'),
    UNIQUE (job_id, version),
    UNIQUE (id, job_id),
    CHECK ((approved_by IS NULL) = (approved_at IS NULL)),
    CHECK (approved_by IS NULL OR length(approved_by) > 0)
);
ALTER TABLE matching.job_ref ADD FOREIGN KEY
    (current_job_version_id, id) REFERENCES matching.job_version (id, job_id);
CREATE TABLE matching.requirement (
    id text NOT NULL,
    job_version_id uuid NOT NULL REFERENCES matching.job_version ON DELETE CASCADE,
    parent_id text,
    op text CHECK (op IN ('AND','OR')),
    kind text NOT NULL CHECK (kind IN ('MANDATORY','PREFERRED','EDUCATION','CAREER','CONDITION')),
    scoring_mode text CHECK (scoring_mode IN ('RULE','EVIDENCE','HUMAN')),
    points integer NOT NULL CHECK (points BETWEEN 0 AND 100),
    predicate_json jsonb,
    source_quote text NOT NULL CHECK (length(source_quote) > 0),
    PRIMARY KEY (job_version_id, id),
    FOREIGN KEY (job_version_id, parent_id) REFERENCES matching.requirement (job_version_id, id)
        DEFERRABLE INITIALLY DEFERRED,
    CHECK ((op IS NULL) <> (scoring_mode IS NULL)),
    CHECK (id IS DISTINCT FROM parent_id)
);
CREATE TABLE matching.embedding (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    profile_version_id uuid NOT NULL REFERENCES matching.profile_version ON DELETE CASCADE,
    chunk_id text NOT NULL,
    model_digest text NOT NULL,
    preprocess_version text NOT NULL,
    embedding extensions.vector(1024) NOT NULL CHECK (extensions.vector_norm(embedding) > 0),
    UNIQUE (profile_version_id, chunk_id, model_digest, preprocess_version)
);
CREATE TABLE matching.job_embedding (
    job_version_id uuid NOT NULL REFERENCES matching.job_version ON DELETE CASCADE,
    query_template_version text NOT NULL,
    model_digest text NOT NULL,
    embedding extensions.vector(1024) NOT NULL CHECK (extensions.vector_norm(embedding) > 0),
    PRIMARY KEY (job_version_id, query_template_version, model_digest)
);

CREATE TABLE matching.sync_run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    source text NOT NULL REFERENCES matching.source_state,
    scope_hash text NOT NULL,
    source_epoch bigint NOT NULL,
    type text NOT NULL CHECK (type IN ('POLL','ID_SNAPSHOT','CONTENT_SNAPSHOT')),
    state text NOT NULL DEFAULT 'RUNNING' CHECK
        (state IN ('RUNNING','SUSPECT','FAILED','COMPLETE','APPLIED')),
    snapshot_started_at timestamptz NOT NULL,
    finished_at timestamptz,
    row_count bigint NOT NULL DEFAULT 0 CHECK (row_count >= 0),
    expected_count bigint CHECK (expected_count >= 0),
    validation_json jsonb NOT NULL DEFAULT '{}'
);
ALTER TABLE matching.source_record ADD FOREIGN KEY (last_seen_snapshot)
    REFERENCES matching.sync_run ON DELETE SET NULL;
CREATE TABLE matching.ledger_snapshot (
    run_id uuid NOT NULL REFERENCES matching.sync_run ON DELETE CASCADE,
    source_ref text NOT NULL,
    content_hash text,
    source_updated_at timestamptz,
    active boolean NOT NULL DEFAULT true,
    processing_allowed boolean NOT NULL DEFAULT true,
    PRIMARY KEY (run_id, source_ref)
);
CREATE TABLE matching.revocation (
    journal_id uuid PRIMARY KEY,
    subject_hmac text NOT NULL CHECK (subject_hmac ~ '^[0-9a-f]{64}$'),
    identity_key_version text NOT NULL,
    scope text NOT NULL CHECK (length(scope) > 0),
    generation bigint NOT NULL CHECK (generation > 0),
    operation text NOT NULL DEFAULT 'REVOKE' CHECK (operation IN ('REVOKE','SUPERSEDE')),
    effective_at timestamptz NOT NULL,
    applied_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    purge_state text NOT NULL DEFAULT 'PENDING' CHECK (purge_state IN ('PENDING','PURGED','EXEMPT')),
    UNIQUE (subject_hmac, identity_key_version, scope, generation)
);
CREATE TABLE matching.audit (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    actor_id text NOT NULL,
    action text NOT NULL,
    entity_id uuid,
    timestamp timestamptz NOT NULL DEFAULT clock_timestamp(),
    minimal_metadata jsonb NOT NULL DEFAULT '{}'
);

CREATE FUNCTION matching.eligible_profile(profile_id uuid, operation text)
RETURNS boolean
LANGUAGE sql VOLATILE SET search_path = pg_catalog, matching
AS $$
    SELECT operation IN ('parse','embed','search','evaluate','review','notify')
       AND EXISTS (
        SELECT 1
        FROM matching.profile_version p
        JOIN matching.candidate_ref c ON c.id = p.candidate_id
        JOIN matching.engine_state s ON s.singleton AND s.journal_healthy
            AND s.journal_verified_at > clock_timestamp() - interval '5 minutes'
        JOIN matching.engine_release er ON er.id = s.active_release_id AND er.state = 'APPROVED'
        WHERE p.id = profile_id
          AND c.active AND c.processing_allowed AND c.tombstoned_at IS NULL
          AND c.current_profile_version_id = p.id
          AND c.processing_expires_at > clock_timestamp()
          AND (operation NOT IN ('evaluate','notify') OR p.quality = 'DETAIL')
          AND EXISTS (SELECT 1 FROM matching.profile_source x WHERE x.profile_version_id = p.id)
          AND NOT EXISTS (
            SELECT 1 FROM matching.profile_source x
            JOIN matching.source_record sr ON sr.id = x.source_record_id
            JOIN matching.source_state ss ON ss.source = sr.source
            JOIN matching.processing_grant g ON g.id = x.grant_id
            WHERE x.profile_version_id = p.id AND (
                sr.revoked_at IS NOT NULL OR sr.current_hash <> x.source_content_hash
                OR ss.health = 'BLOCKED'
                OR ss.last_id_snapshot_success IS NULL
                OR ss.last_id_snapshot_success <= clock_timestamp() - interval '75 minutes'
                OR ss.last_content_snapshot_success IS NULL
                OR ss.last_content_snapshot_success <= clock_timestamp() - interval '26 hours'
                OR (ss.poll_trusted AND (ss.last_poll_success IS NULL
                    OR ss.last_poll_success <= clock_timestamp() - interval '10 minutes'))
                OR g.purpose <> 'talent_matching' OR NOT operation = ANY(g.allowed_ops)
                OR g.valid_from > clock_timestamp() OR g.valid_to <= clock_timestamp()
                OR g.retention_until <= clock_timestamp() OR g.revoked_at IS NOT NULL
                OR EXISTS (
                    SELECT 1 FROM matching.processing_grant newer
                    WHERE newer.source_record_id = g.source_record_id
                      AND newer.purpose = g.purpose AND newer.version > g.version
                )
            )
          )
          AND NOT EXISTS (
            SELECT 1 FROM matching.source_record sr
            JOIN matching.revocation v ON v.subject_hmac = sr.subject_hmac
                AND v.identity_key_version = sr.identity_key_version
            WHERE sr.candidate_id = c.id AND v.operation = 'REVOKE'
              AND (v.scope = 'subject' OR (
                v.scope = 'source:' || sr.source AND EXISTS (
                    SELECT 1 FROM matching.profile_source x
                    WHERE x.profile_version_id = p.id AND x.source_record_id = sr.id
                )
              ))
              AND v.effective_at <= clock_timestamp()
              AND NOT EXISTS (
                SELECT 1 FROM matching.revocation newer
                WHERE newer.subject_hmac = v.subject_hmac
                  AND newer.identity_key_version = v.identity_key_version
                  AND newer.scope = v.scope AND newer.generation > v.generation
                  AND newer.effective_at <= clock_timestamp()
              )
          )
       );
$$;

CREATE FUNCTION matching.eligible_job(version_id uuid)
RETURNS boolean
LANGUAGE sql VOLATILE SET search_path = pg_catalog, matching
AS $$
    SELECT EXISTS (
        SELECT 1 FROM matching.job_version v
        JOIN matching.job_ref j ON j.id = v.job_id
        WHERE v.id = version_id AND j.active AND j.current_job_version_id = v.id
          AND v.approved_at <= clock_timestamp()
    );
$$;

CREATE FUNCTION matching.eligible_evaluation(
    profile_id uuid, version_id uuid, release_id uuid,
    candidate_generation bigint, job_generation bigint, operation text
)
RETURNS boolean
LANGUAGE sql VOLATILE SET search_path = pg_catalog, matching
AS $$
    SELECT matching.eligible_profile(profile_id, operation)
       AND matching.eligible_job(version_id)
       AND EXISTS (
         SELECT 1 FROM matching.engine_state s
         JOIN matching.profile_version p ON p.id = profile_id
         JOIN matching.candidate_ref c ON c.id = p.candidate_id
         JOIN matching.job_version v ON v.id = version_id
         JOIN matching.job_ref j ON j.id = v.job_id
         WHERE s.singleton AND s.active_release_id = release_id
           AND c.generation = candidate_generation AND j.generation = job_generation
       );
$$;

CREATE FUNCTION matching.immutable_version()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, matching AS $$
BEGIN
    RAISE EXCEPTION 'version content is immutable' USING ERRCODE = '23514';
END;
$$;
CREATE TRIGGER immutable_profile BEFORE UPDATE ON matching.profile_version
    FOR EACH ROW EXECUTE FUNCTION matching.immutable_version();
CREATE TRIGGER immutable_job BEFORE UPDATE ON matching.job_version
    FOR EACH ROW EXECUTE FUNCTION matching.immutable_version();
CREATE TRIGGER immutable_provenance BEFORE UPDATE ON matching.profile_source
    FOR EACH ROW EXECUTE FUNCTION matching.immutable_version();
CREATE TRIGGER immutable_evidence BEFORE UPDATE ON matching.evidence
    FOR EACH ROW EXECUTE FUNCTION matching.immutable_version();

CREATE FUNCTION matching.immutable_manifest()
RETURNS trigger LANGUAGE plpgsql SET search_path = pg_catalog, matching AS $$
BEGIN
    IF NEW.manifest_digest IS DISTINCT FROM OLD.manifest_digest OR NEW.manifest IS DISTINCT FROM OLD.manifest THEN
        RAISE EXCEPTION 'release manifest is immutable' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER immutable_manifest BEFORE UPDATE ON matching.engine_release
    FOR EACH ROW EXECUTE FUNCTION matching.immutable_manifest();

COMMIT;
