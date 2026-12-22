-- Canonical AI-service PostgreSQL schema for isolated local testing & migrations.
-- Dimension matches sentence-transformers/all-MiniLM-L6-v2 (384).

CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS courses (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id uuid NOT NULL,
    name text NOT NULL,
    code text,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE courses
    ADD COLUMN IF NOT EXISTS code text;

CREATE TABLE IF NOT EXISTS documents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    filename text NOT NULL,
    page_count integer NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'processing'
        CHECK (status IN ('processing', 'ready', 'failed', 'deleted')),
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS document_chunks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    document_id uuid NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    page_number integer NOT NULL,
    chunk_index integer NOT NULL,
    content text NOT NULL,
    embedding vector(384),
    content_tsv tsvector GENERATED ALWAYS AS (to_tsvector('english', content)) STORED,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (document_id, page_number, chunk_index)
);

CREATE INDEX IF NOT EXISTS idx_documents_course_id
    ON documents (course_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_course_id
    ON document_chunks (course_id);

CREATE INDEX IF NOT EXISTS idx_document_chunks_content_tsv
    ON document_chunks USING gin (content_tsv);

-- Optional ANN vector index templates (see benchmarks/eval_m4/ for measured tradeoffs):
-- HNSW (supports incremental inserts, higher RAM/build cost):
--   CREATE INDEX idx_document_chunks_emb_hnsw
--       ON document_chunks USING hnsw (embedding vector_cosine_ops)
--       WITH (m = 16, ef_construction = 64);
-- IVFFlat (smaller build cost, requires populated table before training lists):
--   CREATE INDEX idx_document_chunks_emb_ivfflat
--       ON document_chunks USING ivfflat (embedding vector_cosine_ops)
--       WITH (lists = 100);
