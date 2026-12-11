BEGIN;

ALTER TABLE matching.source_record
    ADD COLUMN source_updated_at timestamptz,
    ADD COLUMN source_sequence bigint CHECK (source_sequence >= 0);
ALTER TABLE matching.ledger_snapshot
    ADD COLUMN source_sequence bigint CHECK (source_sequence >= 0);

-- Intake metadata is insufficient authority to retrieve or parse source bytes.
CREATE TABLE matching.source_intake (
    source text NOT NULL REFERENCES matching.source_state,
    source_ref text NOT NULL,
    content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
    run_id uuid NOT NULL REFERENCES matching.sync_run,
    observed_at timestamptz NOT NULL,
    PRIMARY KEY (source, source_ref)
);

CREATE TABLE matching.rebuild_request (
    candidate_id uuid NOT NULL REFERENCES matching.candidate_ref,
    generation bigint NOT NULL,
    cause text NOT NULL CHECK (cause IN ('SOURCE_CHANGED', 'SOURCE_WITHDRAWN', 'DIRECT_REVOKE')),
    requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (candidate_id, generation)
);

ALTER TABLE matching.engine_state
    ADD COLUMN journal_enable_allowed boolean NOT NULL DEFAULT false,
    ADD COLUMN journal_sequence bigint NOT NULL DEFAULT 0 CHECK (journal_sequence >= 0),
    ADD COLUMN journal_digest text NOT NULL DEFAULT repeat('0', 64)
        CHECK (journal_digest ~ '^[0-9a-f]{64}$');

ALTER TABLE matching.revocation
    ADD COLUMN grant_ref uuid,
    ADD CONSTRAINT revocation_grant_matches_operation
        CHECK ((operation = 'SUPERSEDE') = (grant_ref IS NOT NULL));

-- Internal transactional intent. It has no external delivery path.
CREATE TABLE matching.revocation_event (
    journal_id uuid PRIMARY KEY REFERENCES matching.revocation,
    requested_at timestamptz NOT NULL DEFAULT clock_timestamp()
);

COMMIT;
