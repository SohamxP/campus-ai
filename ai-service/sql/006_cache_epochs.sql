-- Cross-process cache epoch tracking for consistent retrieval invalidation.
-- Depends on 001_ai_schema.sql and 005_rls_and_runtime_reliability.sql.

CREATE TABLE IF NOT EXISTS course_cache_epochs (
    course_id uuid PRIMARY KEY REFERENCES courses(id) ON DELETE CASCADE,
    epoch bigint NOT NULL DEFAULT 1,
    updated_at timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE ON course_cache_epochs TO campusai_app;

ALTER TABLE course_cache_epochs ENABLE ROW LEVEL SECURITY;
ALTER TABLE course_cache_epochs FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS course_cache_epochs_tenant_isolation ON course_cache_epochs;
CREATE POLICY course_cache_epochs_tenant_isolation ON course_cache_epochs
    FOR ALL TO campusai_app
    USING (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = course_cache_epochs.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    )
    WITH CHECK (
        EXISTS (
            SELECT 1 FROM courses c
            WHERE c.id = course_cache_epochs.course_id
              AND c.user_id = NULLIF(current_setting('app.current_user_id', true), '')::uuid
        )
    );
