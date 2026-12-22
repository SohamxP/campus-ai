-- Durable PostgreSQL-backed ingestion job queue (no Redis/Kafka required).
-- Depends on 001_ai_schema.sql.

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS content_sha256 text;

CREATE TABLE IF NOT EXISTS ingestion_jobs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    idempotency_key text NOT NULL UNIQUE,
    payload_bytes bytea,
    payload_path text,
    status text NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'running', 'succeeded', 'failed', 'dead_letter')),
    attempt_count integer NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    max_attempts integer NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    available_at timestamptz NOT NULL DEFAULT now(),
    lease_owner text,
    lease_expires_at timestamptz,
    heartbeat_at timestamptz,
    progress_stage text NOT NULL DEFAULT 'queued',
    progress_pct integer NOT NULL DEFAULT 0 CHECK (progress_pct BETWEEN 0 AND 100),
    chunks_total integer NOT NULL DEFAULT 0 CHECK (chunks_total >= 0),
    chunks_written integer NOT NULL DEFAULT 0 CHECK (chunks_written >= 0),
    last_error text,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    completed_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_claimable
    ON ingestion_jobs (available_at, created_at)
    WHERE status = 'pending';

CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_expired_lease
    ON ingestion_jobs (lease_expires_at)
    WHERE status = 'running';

CREATE INDEX IF NOT EXISTS idx_ingestion_jobs_document_id
    ON ingestion_jobs (document_id);
