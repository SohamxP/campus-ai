-- Production-equivalent non-superuser runtime role, permanent RLS policies,
-- and PostgreSQL-backed distributed token-bucket admission control.
-- Depends on 001_ai_schema.sql through 004_queue_lifecycle_link.sql.

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'campusai_app') THEN
        CREATE ROLE campusai_app NOLOGIN NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
    END IF;
END
$$;

GRANT USAGE ON SCHEMA public TO campusai_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON
    courses, documents, document_versions, document_chunks, ingestion_jobs
    TO campusai_app;
GRANT SELECT ON index_versions TO campusai_app;

-- Enable permanent Row-Level Security on all tenant-scoped tables.
ALTER TABLE courses ENABLE ROW LEVEL SECURITY;
ALTER TABLE courses FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS courses_tenant_isolation ON courses;
CREATE POLICY courses_tenant_isolation ON courses
    FOR ALL TO campusai_app
    USING (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid)
    WITH CHECK (user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid);

ALTER TABLE documents ENABLE ROW LEVEL SECURITY;
ALTER TABLE documents FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS documents_tenant_isolation ON documents;
CREATE POLICY documents_tenant_isolation ON documents
    FOR ALL TO campusai_app
    USING (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = documents.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = documents.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

ALTER TABLE document_versions ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_versions FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS document_versions_tenant_isolation ON document_versions;
CREATE POLICY document_versions_tenant_isolation ON document_versions
    FOR ALL TO campusai_app
    USING (
        EXISTS (
            SELECT 1 FROM documents d
            JOIN courses c ON c.id = d.course_id
            WHERE d.id = document_versions.document_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM documents d
            JOIN courses c ON c.id = d.course_id
            WHERE d.id = document_versions.document_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

ALTER TABLE document_chunks ENABLE ROW LEVEL SECURITY;
ALTER TABLE document_chunks FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS document_chunks_tenant_isolation ON document_chunks;
CREATE POLICY document_chunks_tenant_isolation ON document_chunks
    FOR ALL TO campusai_app
    USING (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = document_chunks.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = document_chunks.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

ALTER TABLE ingestion_jobs ENABLE ROW LEVEL SECURITY;
ALTER TABLE ingestion_jobs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ingestion_jobs_tenant_isolation ON ingestion_jobs;
CREATE POLICY ingestion_jobs_tenant_isolation ON ingestion_jobs
    FOR ALL TO campusai_app
    USING (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = ingestion_jobs.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = ingestion_jobs.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );

-- Distributed token-bucket table shared across multiple API processes.
CREATE TABLE IF NOT EXISTS rate_limit_buckets (
    bucket_key text PRIMARY KEY,
    tokens double precision NOT NULL,
    refilled_at timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE ON rate_limit_buckets TO campusai_app;
