-- Document versioning, index version metadata, safe replacement & rollback.
-- Depends on 001_ai_schema.sql and 002_ingestion_queue.sql.

CREATE TABLE IF NOT EXISTS index_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE,
    embedding_model text NOT NULL,
    embedding_revision text NOT NULL,
    dimensions integer NOT NULL CHECK (dimensions > 0),
    distance_metric text NOT NULL DEFAULT 'cosine',
    status text NOT NULL DEFAULT 'building'
        CHECK (status IN ('building', 'ready', 'active', 'retired')),
    backfill_cursor uuid,
    backfilled_chunks integer NOT NULL DEFAULT 0 CHECK (backfilled_chunks >= 0),
    is_active boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now(),
    activated_at timestamptz
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_index_versions_single_active
    ON index_versions ((true))
    WHERE is_active = true;

CREATE TABLE IF NOT EXISTS document_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    version_number integer NOT NULL CHECK (version_number >= 1),
    content_sha256 text NOT NULL,
    page_count integer NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'staging'
        CHECK (status IN ('staging', 'ready', 'failed', 'superseded', 'deleted')),
    created_at timestamptz NOT NULL DEFAULT now(),
    published_at timestamptz,
    UNIQUE (document_id, version_number)
);

CREATE INDEX IF NOT EXISTS idx_document_versions_doc_id
    ON document_versions (document_id);

ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS active_version_id uuid REFERENCES document_versions(id) ON DELETE SET NULL;

ALTER TABLE documents
    ADD COLUMN IF NOT EXISTS deleted_at timestamptz;

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS document_version_id uuid REFERENCES document_versions(id) ON DELETE CASCADE;

ALTER TABLE document_chunks
    ADD COLUMN IF NOT EXISTS index_version_id uuid REFERENCES index_versions(id) ON DELETE CASCADE;

-- Replace the legacy unversioned unique constraint with two partial unique indexes
-- so legacy queue writes and multi-version / dual-index blue-green writes coexist cleanly.
ALTER TABLE document_chunks
    DROP CONSTRAINT IF EXISTS document_chunks_document_id_page_number_chunk_index_key;

CREATE UNIQUE INDEX IF NOT EXISTS uq_document_chunks_legacy
    ON document_chunks (document_id, page_number, chunk_index)
    WHERE document_version_id IS NULL;

CREATE UNIQUE INDEX IF NOT EXISTS uq_document_chunks_versioned
    ON document_chunks (document_version_id, index_version_id, page_number, chunk_index)
    WHERE document_version_id IS NOT NULL AND index_version_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_document_chunks_visibility
    ON document_chunks (course_id, index_version_id, document_version_id);
