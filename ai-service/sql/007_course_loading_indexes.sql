-- Additive secondary indexes for owner-scoped dashboard and course workspace loads.
-- Based on docs/course-loading.md audit and benchmarks/eval_m1_course_loading/.
-- DO NOT run automatically against production; apply during a low-traffic window
-- using CREATE INDEX CONCURRENTLY outside a transaction block.
--
-- Note: concept_mastery already uses ON CONFLICT (course_id, topic), so its
-- unique/primary index leads with course_id. Add an explicit index only if
-- production schema inspection shows that constraint is absent.

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_courses_user_created_id
    ON courses (user_id, created_at DESC, id);

CREATE INDEX CONCURRENTLY IF NOT EXISTS idx_documents_course_created_id
    ON documents (course_id, created_at DESC, id);
