# Course loading performance

The dashboard previously loaded the course list and then fetched documents and topic mastery per course, in batches of three. N courses required 1+2N authenticated HTTP requests; course names appeared before metrics, but the metrics burst could contend with other requests. The course workspace fetched metadata and documents separately and waited for a redundant session lookup before clearing its loading state.

The new authenticated dashboard overview executes one owner-scoped aggregate SQL statement, separately grouping documents and mastery to avoid multiplication of counts. It returns metadata and counts, not document text or mastery rows. The workspace route joins one owned course to its document metadata in one query. Both routes preserve authorization; existing routes remain available and the frontend uses the old flow only when the new route is missing. The new frontend keeps one account-scoped in-memory snapshot for up to 60 seconds, immediately revalidates on dashboard navigation and clears on account changes, sign-out and course/document mutations. No localStorage, browser grants, RLS changes, paid services or schema changes. Old-backend fallback is transitional.

Request counts for five courses: 11 to 1 (90.9% fewer HTTP requests). The workspace uses 1 instead of 2. These are structural counts, not measured end-to-end latency. Isolated PostgreSQL fixtures test counts, weighted accuracy, empty results and cross-owner access; browser tests cover snapshot isolation and expiry. Request and SQL-stage logs allow separate warm-path timing. Render free-tier cold starts can still dominate first navigation after idle; this change does not keep the service awake or bypass authentication. The production course and document tables have no user/course secondary indexes in the metadata audit; consider indexes only after examining realistic query plans, not speculative schema changes. Live latency requires user/browser measurements before and after deploy.

## Milestone 1 diagnosis and local measurements (`benchmarks/eval_m1_course_loading/course_loading_report.json`)

Reproduced via `ai-service/evaluation/benchmark_course_loading.py` on an isolated local PostgreSQL 17 cluster (`200` users, `2,000` courses, `10,000` documents, `6,000` `concept_mastery` rows with `PRIMARY KEY (course_id, topic)`):

- `course_overview` SQL: before indexes used `Seq Scan(courses)` + `Seq Scan(documents)` (`177` shared blocks, warm median `0.414 ms`, `EXPLAIN` `0.554 ms`). After adding `idx_courses_user_created_id` and `idx_documents_course_created_id`, used `Bitmap Index/Heap Scan(courses)` + `Index Only Scan(documents)` (`66` shared blocks, warm median `0.069 ms` / `6.0×`, `EXPLAIN` `0.047 ms` / `11.8×`).
- `course_workspace` SQL: before indexes used `Seq Scan(documents)` (`127` shared blocks, warm median `0.261 ms`, `EXPLAIN` `0.217 ms`). After indexes (`6` shared blocks, warm median `0.039 ms` / `6.7×`, `EXPLAIN` `0.008 ms` / `27.1×`).
- HTTP + pooling (local loopback, post-index): unpooled overview `3.480 ms` median (max `14.871 ms`) vs pooled `1.143 ms` (`3.0×`). Legacy `1 + 2N` (`21` sequential requests for 10 courses) `25.614 ms` median vs batched overview `1.143 ms` (`22.4×`). Legacy workspace `2` requests `2.182 ms` vs batched `1.008 ms` (`2.2×`).
- Additive DDL prepared in `ai-service/sql/007_course_loading_indexes.sql` (`CREATE INDEX CONCURRENTLY IF NOT EXISTS`); not executed against production.
- Frontend fixes: reused single session token in `CourseDashboard` / `IndexCourseWorkspace` (eliminates duplicate `supabase.auth.getSession()` calls), passed `AbortSignal` to fallback `listCourses`/`getDocuments`/`getMastery` and document status polling, added owner-checked `courseSnapshot.readCourse` to seed workspace header instantly on navigation, and replaced text-only loading placeholders with skeleton states.
- Limitation: synthetic local loopback measurements exclude production Supabase network RTT/TLS, `PyJWKClient` JWKS refresh HTTPS latency, and Render free-tier cold starts.

## Render cold-start assessment (code & config evidence only)

No `render.yaml`, `Dockerfile`, or `Procfile` is committed in this repository, so service plan/region/timeout settings cannot be verified directly from code. Available evidence:
- `docs/course-loading.md` and `docs/gemini-migration.md` indicate the AI service runs on Render (free-tier cold starts previously noted).
- Startup import cost is bounded for ML: `retrieval_repository.py` lazy-imports `reranker_service` and `embedding_service` lazy-imports `SentenceTransformer` inside functions (no eager `torch` import at FastAPI startup).
- Cold/idle contributors visible in code:
  1. `ai-service/app/db/database.py` configures `min_size=0`, `max_idle=60`, `connect_timeout=5`, so connections drop after 60 s idle and incur a fresh TCP+TLS Postgres handshake on the next request.
  2. `ai-service/app/auth/dependencies.py` uses `PyJWKClient` (default `lifespan=300` s), causing an HTTPS fetch to Supabase JWKS on cold start and after cache expiry.
  3. Cross-origin `Authorization` requests trigger CORS `OPTIONS` preflight (Starlette default `max_age=600` s in `ai-service/app/main.py`).
- **Status:** Render cold starts are a plausible contributor, **not confirmed** as the root cause without live cold-vs-warm browser HARs and `stage=course_overview` / `X-Request-ID` server logs.

## SQL migration safety and deployment requirements (`007_course_loading_indexes.sql`)

- Strictly additive B-tree indexes matching `ai-service/sql/001_ai_schema.sql`: `courses (user_id, created_at DESC, id)` and `documents (course_id, created_at DESC, id)`. Does not alter rows, RLS policies, or API contracts.
- **Not executed on production.** Before applying:
  1. Run one statement at a time with autocommit (PostgreSQL forbids `CREATE INDEX CONCURRENTLY` inside a transaction block, including multi-statement SQL editor batches).
  2. Confirm `courses` and `documents` columns match `001_ai_schema.sql` and verify whether `concept_mastery` already has a `UNIQUE`/`PRIMARY KEY` leading with `course_id` (implied by `study_repository.py` `ON CONFLICT (course_id, topic)`).
  3. If a concurrent build is interrupted, check `pg_index.indisvalid = false` and run `DROP INDEX CONCURRENTLY <name>` before retrying.
  4. Verify disk headroom and index selection afterward with `EXPLAIN (ANALYZE, BUFFERS)` on realistic owner-scoped queries.
- Rollback: `DROP INDEX CONCURRENTLY IF EXISTS idx_courses_user_created_id;` and `DROP INDEX CONCURRENTLY IF EXISTS idx_documents_course_created_id;`.

## Performance optimizations that must carry over to Vue 3 / Frappe UI

1. Use batched `GET /courses/dashboard/overview` and `GET /courses/{id}/workspace` endpoints (keep `1+2N` fallback only if targeting an older backend).
2. Fetch and pass one verified Supabase access token per request burst (never call `getSession()` per course/request).
3. Wire `AbortController` signals to all overview, workspace, fallback, and document-status polling fetches; cancel on route leave, account change, and newer refreshes.
4. Keep single-account, bounded-TTL (`60s`) **in-memory** course snapshot with ownership assertion; clear on sign-out, account switch, and course/document mutations. Never persist private course data across users or in `localStorage`.
5. Seed course workspace header from `readCourse(owner, courseId)` for instant navigation feedback while refreshing documents in the background.
6. Render skeleton cards/rows matching final layout instead of blocking blank text states.
