# CampusAI Engineering Backlog

Technical tracker for upgrading CampusAI into a rigorously evaluated retrieval,
vector search, and distributed document-processing system.

Target hardware: Apple M4 MacBook Air, 16 GB unified memory, passive cooling.
Scope constraint: local isolated PostgreSQL/pgvector and local models only; no
modifications to production Supabase, deployed services, or paid API resources.

## Milestones

| # | Milestone | Status | Key Artifact / Evidence |
| --- | --- | --- | --- |
| 1 | Reproducible baseline | Done | `benchmarks/baseline/environment.json`, `ai-service/evaluation/evaluate_retrieval.py`, `ai-service/evaluation/results.txt`, `ai-service/tests/test_evaluation_metrics.py` |
| 2 | Realistic retrieval evaluation | Done | `benchmarks/datasets/DATASET_CARD.md`, `benchmarks/datasets/campus_synthetic/`, `benchmarks/eval_m2/*.json`, `ai-service/evaluation/{metrics,prepare_beir_scifact,build_synthetic_dataset,run_benchmark}.py`, `ai-service/tests/test_ir_metrics.py` |
| 3 | Retrieval and ranking optimization | Done | `benchmarks/eval_m3/retrieval_optimization_report.json`, `benchmarks/eval_m3/pareto_scifact_test.svg`, `ai-service/evaluation/{retrieval_components,optimize_retrieval}.py`, `ai-service/tests/test_retrieval_tuning.py` |
| 4 | Vector database scaling | Done (stress case) | `benchmarks/eval_m4/pgvector_scaling_report.json` (synthetic uniform-on-`S^383` worst-case stress run) |
| 4b | Realistic semantic pgvector scaling benchmark | Done | `ai-service/evaluation/benchmark_pgvector_semantic.py`, `benchmarks/eval_m4_semantic/pgvector_semantic_report.json`, `benchmarks/eval_m4_semantic/pgvector_semantic_pareto.svg` |
| 5 | Durable ingestion and distributed workers | Done | `ai-service/sql/002_ingestion_queue.sql`, `ai-service/app/worker/{queue,runner}.py`, `ai-service/tests/test_durable_queue.py`, `ai-service/evaluation/benchmark_queue.py`, `benchmarks/eval_m5/durable_queue_report.json` |
| 6 | Document and index lifecycle | Done | `ai-service/sql/003_document_lifecycle.sql`, `ai-service/app/db/lifecycle.py`, `ai-service/tests/test_lifecycle.py` |
| 6b | End-to-end API, retrieval, and lifecycle integration | Done | `ai-service/sql/004_queue_lifecycle_link.sql`, wired `app/api/documents.py`, `app/db/retrieval_repository.py`, `app/worker/{queue,runner}.py`, `ai-service/tests/test_e2e_lifecycle_api.py` |
| 7 | Answer quality and tenant isolation | Done | `ai-service/app/services/generation_service.py`, `ai-service/evaluation/answer_eval.py`, `ai-service/tests/test_security_and_isolation.py`, `docs/HUMAN_REVIEW_PROTOCOL.md`, `benchmarks/eval_m7/answer_eval_simulated_report.json` |
| 8 | Distributed reliability and load testing | Done (`/health/ready` & `/` baseline) | `benchmarks/eval_m8/` (open-loop health/root baseline; real retrieval saturation moved to Task 8b) |
| 8b | Real retrieval saturation and recovery benchmark | Done | `ai-service/sql/006_cache_epochs.sql`, `ai-service/evaluation/benchmark_retrieval_saturation.py`, thread-safe `embedding_service.py` lock, RLS `ContextVar` fix, `benchmarks/eval_m8b/` |
| 9 | Public engineering evidence | Done | `docs/ENGINEERING_CASE_STUDY.md`, `docs/REPRODUCIBILITY.md`, updated `README.md` (now includes Task 8b results) |
| 10 | Interactive Engineering Showcase | Deferred (for Codex) | Requirements preserved below; do not implement in backend release |
| — | Final backend release audit | Done | `docs/MIGRATION_AND_ROLLOUT.md`, fixed `backend/package.json` duplicate key, removed `pytest` from `requirements-production.txt`, redacted path in `environment.json`, verified active `pg_terminate_backend` recovery, full AI/backend/web regression |

## Milestone 1: Baseline Audit Findings

### Architecture Snapshot (branch `perf/retrieval-infrastructure` from `b7beaac`)
- **Retrieval** (`ai-service/app/db/retrieval_repository.py`):
  - Exact cosine scan via pgvector (`dc.embedding <=> %s`) filtered by `course_id`; no HNSW/IVFFlat index DDL present in repo.
  - PostgreSQL FTS (`to_tsvector('english', dc.content) @@ websearch_to_tsquery('english', %s)` with `ts_rank_cd`), no GIN index DDL present in repo.
  - RRF (`k=60`) with `candidate_limit = max(limit * 2, 20)`.
  - Reranking (`retrieve_reranked_chunks`): calls `retrieve_hybrid_chunks` with `limit=max(limit * 4, 20)` (which fetches `40` vector + `40` keyword candidates), then scores with `cross-encoder/ms-marco-MiniLM-L-6-v2`.
- **Embeddings & Reranking**:
  - `embedding_service.py`: `sentence-transformers/all-MiniLM-L6-v2` (384 dims, cached revision `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`), L2-normalized. Instantiates `OpenAI` client at module import time even when `embedding_provider == "local"`.
  - `reranker_service.py`: `cross-encoder/ms-marco-MiniLM-L-6-v2` (cached revision `233902d25c440f23af6f7d6e94d2946bac0bee0a`), loaded eagerly at module import time.
- **Ingestion** (`ai-service/app/api/documents.py`, `services/pdf_service.py`, `db/chunk_repository.py`):
  - Runs in-process via FastAPI `BackgroundTasks` (no durable queue, retries, leases, heartbeats, idempotency, or crash recovery).
  - Character chunking (`chunk_size=1200`, `overlap=200`), no guard against `overlap >= chunk_size`.
  - One-row-at-a-time chunk `INSERT`s inside a single connection without unique `(document_id, page_number, chunk_index)` or content hash deduplication.
- **Database & Reliability** (`ai-service/app/db/database.py`, `backend/supabase/schema.sql`):
  - Opens a new `psycopg.connect` per query (no connection pool).
  - `backend/supabase/schema.sql` only defines `users`, `events`, and `marketplace_listings`; DDL for `courses`, `documents`, `document_chunks`, and indexes is missing from the repository.
  - No timeouts, structured logs, trace correlation, admission control, or health readiness check against PostgreSQL.
- **Auth & Generation**:
  - `auth/dependencies.py`: RS256/ES256 JWT verification via Supabase JWKS.
  - `auth/authorization.py`: course ownership enforced via `require_course_owner` returning 404 on mismatch.
  - `generation_service.py`: OpenAI Responses API with extractive fallback on `OpenAIError`; no prompt-injection hardening or citation validation.
- **Miscellaneous**:
  - `backend/package.json` contains a duplicate `"dependencies"` JSON key.
  - `ai-service/requirements.txt` and `requirements-production.txt` contain `pytest` and lack upper/lockfile reproducibility guarantees.

### Metric Terminology Correction
- Original `ai-service/evaluation/evaluate_retrieval.py` named binary presence `any(...)` as `recall_at_k`. That actually computes **Hit@k**.
- Original `ai-service/evaluation/results.txt` labeled those figures `Recall@1/3/5`; updated with an explicit correction header preserving the exact historical values as `Hit@1/3/5`.
- `evaluate_retrieval.py` now implements separate `hit_at_k` (binary) and `recall_at_k` (fraction of unique expected `(filename, page_number)` pairs in top `k`), lazy-imports DB/ML modules for clean testing, records `embed_ms`/`retrieve_ms`/`total_ms` latency distributions, and supports `--output-json`.

### Baseline Evidence
- Existing CI-safe suite (`ai-service`): **25 passed** in 4.27s (offline HF mode, excluding DB test `tests/test_database.py`).
- Environment & dataset manifest generated via `ai-service/evaluation/capture_baseline_env.py` -> `benchmarks/baseline/environment.json`.
- Metric unit tests added in `ai-service/tests/test_evaluation_metrics.py`.

## Key Decisions
1. Isolate all DB tests and benchmarks to a local PostgreSQL instance; never touch `ai-service/.env` or production Supabase.
2. Prefer PostgreSQL-backed durable queues over Redis/Kafka to minimize moving parts and memory footprint on 16 GB unified memory.
3. Run cached HuggingFace models with `HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1` for deterministic offline execution.
4. Keep local agent instructions in `AGENTS.md` excluded via `.git/info/exclude`.

## Blockers & Limitations
- **Historical evaluation non-reproducible**: Source PDFs referenced by `questions.json` (`chapter02.pdf`, `chapter03.pdf`, `Handout.pdf`) and `questions_single_layer.json` (`Single_Layer_Neural_Network.pdf`) are absent from the repository.
- **pgvector local availability (resolved in M4)**: Compiled and installed `pgvector 1.0.0` against Homebrew `postgresql@17` (`17.10`) without upgrading shared system libraries. Isolated PG clusters can now run in `/tmp` for Milestones 5–6.
- **High-dimensional synthetic ANN recall**: In M4's synthetic workload, isotropic noise (`0.25 * N(0, I_384)`, norm ≈ 4.9) dominated unit cluster centers (norm 1.0), yielding worst-case uniform-on-`S^383` ANN recall (`hnsw_ef100=0.251`, `ivfflat_p20=0.373` at 100K); real embeddings have lower intrinsic dimensionality. 1M scale was safely capped at 100K (projected heap `1.57 GB`, HNSW `1.95 GB`).
- **Missing AI schema DDL (resolved in M4)**: Canonical migration added at `ai-service/sql/001_ai_schema.sql`.

## Deferred Milestone 10 — Interactive Engineering Showcase (for Future Codex Implementation)

Preserve all existing CampusAI functionality and UI style. Implement a responsive, public-safe showcase route in `apps/web` using actual APIs and committed benchmark artifacts (never fabricate live metrics; protect admin/private data):
- Retrieval inspector comparing lexical, dense, and hybrid search.
- Source highlighting and citation navigation.
- Live ingestion progress, processing stages, and failure states.
- Document version history and replacement status.
- Interactive retrieval quality, latency, and vector index benchmark comparisons using committed JSON artifacts (`benchmarks/eval_m3/`, `benchmarks/eval_m4/`, `benchmarks/eval_m4_semantic/`, `benchmarks/eval_m5/`, `benchmarks/eval_m8/`, `benchmarks/eval_m8b/`).
- Safe public demonstration using synthetic or licensed public data only.
- Responsive, polished UI consistent with the existing Next.js application.

## Frontend implementation checklist

- [x] Workspace foundation, keyboard navigation, connection feedback and public Engineering Lab entry.
- [x] Grounded study workflows and citation inspection.
- [x] Interactive retrieval and ranking comparisons.
- [x] Vector index configuration and workload explorer.
- [x] Durable ingestion and version lifecycle scenarios.
- [x] Reliability, isolation and saturation experiments.
- [x] Architecture explorer and case study.
- [x] Release audit, screenshots and reproducibility checks.

### Frontend milestone 1 verification

- Compared ESLint diagnostics by file, rule, severity and message against a clean export of `2337e6e` using the same installed dependencies. Both initially produced six errors and four warnings. Removed redundant loading resets in the course-keyed quiz and flashcard panels and a redundant request counter increment during dashboard cleanup. The final count is four errors and three warnings, all inherited.
- Remaining lint covers conversation owner and cancellation refs, progress and review queue loading effects and dependencies, and theme restoration after hydration. Changes to account switching, request lifecycles and persisted theme initialization warrant dedicated regression coverage.
- All 20 frontend tests passed. The Next.js production build, including TypeScript, passed in an isolated copy using loopback service URLs and a dummy key. The existing Google Fonts integration required network access at build time.
- Tested the built app in fresh anonymous Chrome contexts at 1280 and 375 pixels wide. Verified Lab entry, theme switching, workspace redirect to sign-in, return to Lab, and denial of anonymous course access. The checked pages fit both viewports. With synthetic preview routes enabled locally, keyboard skip links moved focus to the dashboard and study content, Flashcards navigation worked, and the mobile materials link focused the materials panel.
- The browser checks recorded no external or bearer-authenticated requests. All six report and documentation targets exist at the pinned commit and returned HTTP 200 to separate anonymous GitHub requests. Authenticated tenant isolation was outside this frontend-only check.

### Frontend milestone 2 verification

- Inline citations and retrieved passage rows open a keyboard-accessible dialog with the filename and PDF page. The authenticated path uses the existing course-scoped excerpt endpoint. The preview uses a labeled fictional passage. The source list distinguishes cited passages from other retrieved passages and explains the scope of citation checks.
- Production build, TypeScript and 20 frontend tests passed. Desktop Chrome used synthetic session and API fixtures to exercise a streamed answer containing a bold citation, bearer-authenticated excerpt requests, failure and retry. Mobile Chrome exercised the fictional study preview. Both verified the source list, page reference, Escape dismissal and focus restoration. Live model output and production services were outside these checks.

### Frontend milestone 3 verification

- The public retrieval route compares five ranking methods across four selected synthetic test queries. The replay stores up to ten passage IDs per method and shows the first five. Expand any result or the relevance judgments to inspect the underlying text.
- Regenerate the fixture from the repository root with `cd ai-service && .venv/bin/python -m evaluation.export_ranking_lab`. The script uses cached CPU models at the revisions in the original report. Two independent exports produced identical bytes. The SciFact leaderboard and per-query examples match the committed report exactly. SciFact examples expose recorded scores and judged IDs only.
- Production build, TypeScript, route lint and all 20 frontend tests passed. Anonymous Chrome checks at 375px and 1280px verified all four queries across five methods, passage expansion, benchmark sorting, claim selection, raw data and evidence targets. Neither browser session made external or authenticated requests.

### Frontend milestone 4 verification

- Added public `/engineering-lab/vectors` explorer backed by `apps/web/public/lab/vectors.json`, a verbatim snapshot of `benchmarks/eval_m4_semantic/pgvector_semantic_report.json` and `benchmarks/eval_m4/pgvector_scaling_report.json`. Updated `/engineering-lab` to link directly to the new route.
- Covers exact scan, IVFFlat and HNSW with an interactive recall-latency Pareto chart (p50/p95 toggle, log/linear axis, recall target filter, 17K/100K/stress overlay), keyboard-selectable points and table rows, recorded `EXPLAIN ANALYZE` plans, course-scoped hot/cold filtering (including IVFFlat under-filling and HNSW iterative scan), build/storage/300-row write overhead, 100K concurrency snapshot, semantic-vs-synthetic comparison, and the unexecuted 1M projection.
- Verified verbatim artifact fidelity via `apps/web/tests/vectors-lab.test.mjs`, all 21 frontend tests, zero lint errors/warnings on touched files, TypeScript check and Next.js production build.

### Frontend milestone 5 verification

- Added public `/engineering-lab/ingestion` explorer backed by `apps/web/public/lab/ingestion.json` (verbatim copy of `benchmarks/eval_m5/durable_queue_report.json`) and updated `/engineering-lab` to link directly to it.
- Clearly separates recorded PostgreSQL 17 OS-worker throughput/SIGKILL recovery data from deterministic step-through simulations covering `FOR UPDATE SKIP LOCKED` claiming, leases, fencing (`lease_owner`), idempotency keys, exponential backoff retries, dead-letter isolation, atomic version swaps, failed staging, soft delete, and resumable index backfill/switch/rollback.
- Left authenticated course workspace unchanged because job-progress and version-history GET endpoints are not exposed and production feature flags remain off (`POST /documents/{id}/replace` requires `ingestion_mode=queue` and `lifecycle_enabled=true`).
- Verified verbatim artifact fidelity via `apps/web/tests/ingestion-lab.test.mjs`, all 22 frontend tests, zero lint errors/warnings on touched files, TypeScript check and Next.js production build.

### Frontend milestone 6 verification

- Added public `/engineering-lab/reliability` explorer backed by `apps/web/public/lab/reliability.json` (verbatim bundle of `benchmarks/eval_m8b/retrieval_saturation_report.json`, `benchmarks/eval_m8b_pooled/retrieval_saturation_report.json` and `benchmarks/eval_m8/load_and_reliability_report.json`) and updated `/engineering-lab` to link directly to it.
- Includes interactive offered-vs-goodput-vs-SLO-goodput and latency percentile charts (log/linear toggle, keyboard-selectable phases), admission policy contrast explicitly labeled non-controlled (no per-user cap vs `per_user=1`), connection pooling summary noting pool-acquire latency was not separately timed, cross-process cache epoch invalidation, active DB backend kill recovery, `campusai_app_login` RLS tenant isolation, and a clearly separated `/health/ready` baseline.
- Verified verbatim artifact fidelity via `apps/web/tests/reliability-lab.test.mjs`, all 23 frontend tests, zero lint errors/warnings on touched files, TypeScript check and Next.js production build.

### Frontend milestone 7 verification

- Added public `/engineering-lab/architecture` explorer (`ArchitectureExplorer.tsx`) with 4 selectable end-to-end flows (ingestion/atomic publish, Q&A hybrid retrieval/streaming citations, worker SIGKILL/DB recovery, tenant isolation/RLS), 10 clickable source-linked components, concise engineering case study, rejected approaches, implemented-vs-default-enabled flag matrix, and scope limitations.
- Upgraded `/engineering-lab` landing page with a 4-metric headline proof strip computed directly from committed `/public/lab/*.json` snapshots plus direct links to all five interactive labs.
- Noted doc drift found during source verification (`MIGRATION_AND_ROLLOUT.md` lists `Retry-After: 1` and unpooled RLS, while `main.py` emits `Retry-After: 5` and `database.py` supports pooled RLS).
- Verified source path existence and `core_config.py` defaults via `apps/web/tests/architecture-lab.test.mjs`, all 25 frontend tests, zero lint errors/warnings on touched files, TypeScript check and Next.js production build.

### Frontend milestone 8 verification (Final Release Audit)

- Resolved all 3 remaining inherited ESLint warnings (`CourseConversation.tsx`, `ProgressPanel.tsx`, `ReviewQueue.tsx`). Full `npm --prefix apps/web run lint` now reports **0 errors and 0 warnings**.
- Fixed doc drift in `docs/MIGRATION_AND_ROLLOUT.md` to match current code (`Retry-After: 5` in `main.py` / `admission.py`; pooled RLS support in `database.py` via `psycopg_pool.ConnectionPool`).
- Added release screenshots under `docs/screenshots/` and updated `README.md` with Engineering Lab navigation and screenshots.
- Verification results: frontend **25/25 tests**, **0 lint errors/warnings**, `tsc --noEmit` passed, `next build` passed (12/12 static pages), backend `tsc` passed, `ai-service` CI-safe pytest **123 passed, 18 skipped (DB-gated), 1 Starlette/anyio deprecation warning**.
- Headless Chrome CDP audit verified **27/27 route × viewport checks** (`375px`, `768px`, `1440px`) across all 5 Engineering Lab routes, `/engineering-lab`, `/auth`, `/design-preview`, and `/design-preview/course`: HTTP 200, 0 horizontal overflows, 0 console/page errors, 0 broken internal links, theme toggle, and all interactive controls (including delayed-flush check confirming ingestion step buttons advance to `Step 3 / 6` and `Step 4 / 5`).
- Branch `feat/engineering-showcase` is fast-forward clean from `origin/main` (0 merge conflicts). Remaining notes: `next/font/google` (`Geist`/`Geist Mono`) requires HTTPS during build; 18 DB-gated pytest cases require local PostgreSQL; 1M-vector scale remains projected only; pool-acquire wait time was not instrumented separately; production flags (`INGESTION_MODE=queue`, `LIFECYCLE_ENABLED=true`, `ENFORCE_DB_RLS=true`) remain opt-in.

## Frappe UI Migration Checklist (`feat/frappe-ui-migration`)

Controlled migration from Next.js/React (`apps/web`) to a parallel Vue 3/Vite frontend using Frappe UI natively, preserving all existing functionality, API contracts, and Engineering Lab artifacts.

- [x] **M1 — Course loading diagnosis & safe improvements** (`benchmarks/eval_m1_course_loading/course_loading_report.json`, `ai-service/evaluation/benchmark_course_loading.py`, `ai-service/sql/007_course_loading_indexes.sql`, `docs/course-loading.md`, `apps/web` session-token reuse, abort cancellation, workspace snapshot seeding, skeleton states)
- [x] **M2 — Frappe UI migration foundation** (parallel Vue 3/Vite app, Router, auth/API contracts, shell, tokens, light/dark themes, Vercel compatibility)
- [x] **M3 — Public landing page & authentication** (positioning, Engineering Lab entry, sign-in/register/reset flows)
- [x] **M4 — Course dashboard & navigation** (distinct cards, search/sort/view toggle, create/edit/delete, progressive stats, empty states)
- [x] **M4b — Dashboard refinements** (compact mobile statistics, name-first navigation, accessible course cards, dark surfaces and secondary text)
- [x] **M5 — AI study workspace & document management** (streaming chat, stop control, saved chats, citation inspector, drag-drop upload, polling, privacy disclosures)
- [x] **M6 — Flashcards, quizzes & learning analytics** (front/back shortcuts, SR scheduling, standard/adaptive quizzes, real mastery data)
- [x] **M7 — Engineering Lab migration** (all 5 routes + raw snapshots, fidelity tests, charts, simulations, anonymous access)
- [x] **M8 — Parity, performance & release audit** (feature matrix, old-vs-new measurements, light/dark screenshots, docs, rollback guide)

### M1 measured course-loading results (local isolated PostgreSQL 17 synthetic)

Dataset: `200` users, `2,000` courses, `10,000` documents, `6,000` `concept_mastery` rows (`PRIMARY KEY (course_id, topic)`). Excludes production Supabase RTT/TLS, JWKS refresh HTTPS latency, and Render cold starts.

| Workload | Before | After | Change |
| --- | ---: | ---: | --- |
| `course_overview` SQL (warm median / blocks) | `0.414 ms` / `177` | `0.069 ms` / `66` | `6.0×` faster, `-62.7%` blocks |
| `course_overview` `EXPLAIN` (warm) | `0.554 ms` | `0.047 ms` | `11.8×` faster (`Seq Scan` → `Index Only Scan`) |
| `course_workspace` SQL (warm median / blocks) | `0.261 ms` / `127` | `0.039 ms` / `6` | `6.7×` faster, `-95.3%` blocks |
| `course_workspace` `EXPLAIN` (warm) | `0.217 ms` | `0.008 ms` | `27.1×` faster |
| HTTP overview (unpooled vs pooled, post-index) | `3.480 ms` (max `14.871`) | `1.143 ms` | `3.0×` faster |
| 10-course dashboard (legacy `21` reqs vs `1` req) | `25.614 ms` | `1.143 ms` | `22.4×` faster locally |
| Workspace (`2` reqs vs `1` req) | `2.182 ms` | `1.008 ms` | `2.2×` faster locally |

Carry-over requirements for the Vue 3/Frappe UI frontend are documented in `docs/course-loading.md`.

### M2 verification (`apps/web-vue`)

- **Dependencies & security audit**:
  - All 3 initial moderate npm advisories traced to one chain: `frappe-ui@1.3.0` (`dev: false`) → `@tailwindcss/typography@0.5.20` (`dev: false`) → `postcss-selector-parser@6.0.10` (`<6.1.5`, GHSA-rj75-hqrm-r3gf, CWE-400/407, CVSS 5.9). Note: npm flags it as `prod`, though `@tailwindcss/typography` is a build-time Tailwind plugin and `postcss-selector-parser` is absent from `dist/`.
  - Applied safe override in `apps/web-vue/package.json` (`"@tailwindcss/typography": { "postcss-selector-parser": "^6.1.6" }`) without downgrading `frappe-ui` or running `npm audit fix --force`. Re-running `npm audit --json` reports **0 vulnerabilities** (`0 info/low/moderate/high/critical`).
  - Found truncated local installs of `@lucide/vue@1.95.0` and `lucide-static@1.95.0` (missing `dist/esm/*.mjs`, `dist/*.d.ts`, and `lucide-static/icons/`). Restored both packages via `npm install --no-audit --no-fund`.
  - **Lockfile integrity repair**: 385/436 entries (including all 17 direct deps) previously lacked `resolved`/`integrity` metadata (only 50 uninstalled optional platform binaries and the 1 overridden `postcss-selector-parser@6.1.6` had it), so `npm ci` passed without SHA-512 verification. Regenerated `apps/web-vue/package-lock.json` in an isolated temp dir with **0 version changes** (`436/436` entries now include `resolved` and `integrity`; optional `@esbuild/*`/`@rollup/*` entries hoisted cleanly). Verified clean `npm ci` in `/tmp` (`386` packages in `2s`, **0 vulnerabilities**), `lint`, `typecheck`, `test` (3/3), `build` (`2.83s`), and **byte-identical `dist/`** (`diff -rq`).
  - **Commit hygiene**: verified `git ls-files --others --exclude-standard apps/web-vue` contains 38 source/config files only (placeholder `.env.example`; no `.env*`, `node_modules/`, `dist/`, credentials, or temp browser scripts).
- **TypeScript & native Frappe UI integration**:
  - Added missing declarations `src/lib/auth-flow.d.mts` and `src/lib/stream-events.d.mts` matching `course-snapshot.d.mts`.
  - Verified native integration: `frappe-ui/vite`, `frappe-ui/tailwind` preset with `darkMode: ['selector', '[data-theme="dark"]']`, `frappe-ui/style.css`, components (`Alert`, `Badge`, `Button`, `Dropdown`, `TextInput`, `Tooltip`), `useColorScheme()`, and `--surface-*`/`--ink-*`/`--outline-*` tokens.
- **Checks**: `npm run lint` (0 errors/warnings), `npm run typecheck` (0 errors), `npm test` (3/3 passed), `npm run build` (passed in `2.83s`).
- **Headless Chrome CDP (`1280×800` & `375×812`)**: verified redirects (`/` → `/auth`, `/courses/cs-101` → `/auth?next=/courses/cs-101`), `/auth`, `/auth/reset-password`, `/welcome`, `/engineering-lab`, `/engineering-lab/vectors`; `0` horizontal overflows, `0` console/page errors, `0` external requests; `useColorScheme()` toggled `dark` (`oklch(0.239 0 0)`) → `light` (`oklch(0.979 0 0)`) and persisted `localStorage.theme` across navigation; mobile drawer opened cleanly with `0` overflow.

### M3 verification (`apps/web-vue`)

- **Public landing & editorial shell**: added `src/components/PublicLayout.vue` (header, mobile menu, Frappe UI `useColorScheme()` toggle, footer, skip link — no admin sidebar on public/auth routes) and rebuilt `src/views/LandingView.vue` with crisp editorial hierarchy, hairline workflow grid, Engineering Lab transparency links (no fake testimonials, gradients, or invented metrics), and closing CTA.
- **Interactive synthetic preview**: added `src/components/ProductPreview.vue` using native Frappe UI `Tabs`, `Badge`, `Button`, and `Progress` (explicitly labeled `Synthetic preview · Not live output`), covering clickable `[1]`/`[2]` citation excerpts, document statuses, flippable spaced-repetition flashcard, interactive quiz check, and fictional mastery bars.
- **Authentication flows**: rebuilt `src/views/AuthView.vue` with native Frappe UI `Password` (show/hide toggle + `Mod+I`), `TextInput`, `Alert`, `Badge`, and `Button`, preserving all existing `apps/web` contracts: `login`/`signup`/`forgot`/`resend` modes, anti-enumeration messages (`isPrivateAccountError`), 60s cooldown timer, `validateNewPassword`, open-redirect guard (`safeNext()`), and isolated in-memory recovery client (`persistSession: false`) on `/auth/reset-password` with immediate hash stripping.
- **Checks**: `npm run lint` (0 errors/warnings), `npm run typecheck` (0 errors), `npm test` (3/3 passed), `npm run build` (`2.94s`). Exported `Password`, `Progress`, and `Tabs` in `frappe-ui.d.ts`.
- **Headless Chrome CDP (`1280×800`, `768×1024`, `375×812`)**: verified light and dark landing views, citation switching (`04-virtual-memory.pdf · p. 15`), flashcard flip, quiz selection feedback, all 4 auth modes + `/auth/reset-password`, protected route redirects, `0` horizontal overflows, `0` console/page errors, `0` external requests. Visually inspected captured screenshots and tightened preview tab labels + citation punctuation spacing (screenshots stored outside repo in session artifact dir).

### M4 verification (`apps/web-vue`)

- **Native Frappe UI dashboard & navigation**: rebuilt `src/views/DashboardView.vue`, `src/components/AppShell.vue`, and `src/components/CourseDialogs.vue` using `Avatar`, `Alert`, `Badge`, `Button`, `Dialog`, `Dropdown`, `Progress`, `Select`, `Skeleton`, `TabButtons`, `TextInput`, `Tooltip`, and `useColorScheme()`. Fixed `Dropdown` prop (`placement` → `side="bottom" align="end"`), removed the sidebar `"Frappe UI"` badge, and added explicit modal descriptions inside `Dialog` `#default` slots.
- **Data layer, caching & M1 carry-over**: added `src/lib/course-service.mjs` (`.d.mts`) and `src/stores/courses.ts` providing single-account 60s in-memory snapshot caching, per-owner in-flight request deduplication, ref-counted `AbortController` cancellation, immediate cancellation on forced refresh/sign-out/account switch, and primary-first emission on the transitional legacy `1+2N` fallback. Updated `src/lib/dashboard.mjs` (`.d.mts`) with deterministic `courseTone`, `formatDocCount`, and per-user device-local recency ID storage (IDs only, no course content).
- **Dashboard UX**: distinct color-accented course cards (grid & list via `TabButtons`), real document counts, quiz accuracy with `Progress` bar shown only when `attempts > 0`, search with clear button, sort (`Newest first`, `Name A–Z`, `Recently opened`), contextual `Dropdown` (`Open`/`Edit`/`Delete`), confirmation dialogs, `Continue studying` row based on actual visits, live sidebar course list, skeleton loading, and useful empty/error states.
- **Checks**: `npm run lint` (0 errors/warnings), `npm run typecheck` (0 errors), `npm test` (9/9 passed including `tests/dashboard.test.mjs` for CRUD validation, recency isolation, request deduplication, ref-counted cancellation, forced-refresh/clear abort, cross-account cache isolation, TTL expiry, and primary-first fallback), `npm run build` (`3.08s` initial, `2.92s` final).
- **Headless Chrome CDP (`1440×900`, `768×1024`, `375×812`)**: verified against a local synthetic fixture server (no external requests, `apps/web` untouched). Cold load `157 ms` wall time (`campus:dashboard-primary` `134 ms`, `campus:dashboard-complete` `149 ms`, `1` overview call); warm return navigation `36 ms` (`1` workspace call, `1` background revalidation call). Verified grid/list switching, search/clear (`5`→`2`→`5`), create/delete CRUD (`5`→`6`→`5`), dropdown & dialogs, loading skeletons (`6`), empty & HTTP 500 error states, light/dark themes, mobile drawer, `0` horizontal overflows, `0` console/page errors, `0` external requests. Visually inspected captured PNGs (stored outside repo in session artifact dir) and fixed dialog description visibility, `Continue studying` 2-item column balancing, and loading/error chrome.

### M4b verification (`apps/web-vue`)

- Built on M4 commit `e2ede4b`. The desktop sidebar and mobile drawer show names above optional codes. Grid and list cards use one full-card course button with a visible focus ring and an independent Frappe dropdown. The book icon is decorative. Mobile statistics share one row. Frappe surface, outline and ink tokens distinguish dark panels and secondary text.
- Lint, typecheck, 9 unit tests and the Vite production build passed. Six synthetic Chrome cases passed at 375×812, 768×1024 and 1440×900 in both themes. They checked horizontal overflow, statistics layout, card date contrast of at least 4.5:1, sidebar and drawer labels, card hit areas, keyboard focus and Enter, list navigation, edit/delete cancellation and one initial overview request. Six full-page PNGs were captured outside the repository.
- To reproduce from `apps/web-vue`, run `VITE_SUPABASE_URL=http://127.0.0.1:54321 VITE_SUPABASE_ANON_KEY=test-key VITE_AI_API_URL=http://127.0.0.1:8001 npm run build`, then `node --test tests/browser/dashboard.mjs` with Playwright available through Node module resolution. Optional environment variables are `CHROME_BIN` for a local browser executable, `DASHBOARD_DIST` for an alternate build directory and `DASHBOARD_SHOTS` for an existing screenshot directory. The test intercepts all browser requests.

### M5 verification (`apps/web-vue`)

- Course navigation immediately seeds the header from the owner-scoped snapshot. Workspace and history requests run concurrently. Each course/account mounts a fresh workspace and cancels outstanding work on exit. The composer stays below the scrollable conversation. Streaming text renders at most once per animation frame. Only validated completions enter history.
- Temporary history stays in memory. Saving starts a new conversation after confirmation and uses the existing revision contract. Interrupted saved requests require a reload before continuing. The composer discloses Gemini and free-tier data use. Saved history requires backend storage support.
- Citation chips open current course-scoped excerpts with filenames and PDF pages. The renderer uses Vue text interpolation and a Markdown subset for headings, lists, bold and code. It displays raw HTML and link syntax as text. General background and citation limitations are labeled.
- The materials panel accepts one PDF by selection or drop. Upload, deletion and refresh use existing endpoints. Pending documents poll serially with backoff from 2 to 30 seconds, pausing while hidden or offline and stopping at terminal states. Failed processing requires another upload because the API has no per-document retry endpoint.
- Passed lint, typecheck, 16 unit tests on Node 22.23.1, Vite production builds and all 12 synthetic Chrome cases (six dashboard and six study). The study checks cover incremental HTTP streaming, cancellation, interrupted and malformed events, inert markup, source fetch failure and retry, saved chat consent and persistence, upload rejection and retry, processing, deletion, course recovery, navigation and account switches. Live provider, production storage and database behavior were outside these local checks.
- Reproduce from `apps/web-vue` with `VITE_SUPABASE_URL=http://127.0.0.1:54321 VITE_SUPABASE_ANON_KEY=test-key VITE_AI_API_URL=/fixture npm run build`, then `node --test tests/browser/study.mjs` with Playwright resolvable by Node. The test uses a loopback server for SSE and intercepts other requests. Set `CHROME_BIN` for a local executable, `STUDY_DIST` for a custom build directory and `STUDY_SHOTS` to an existing capture directory. Use the M4b build settings for dashboard tests.
- Captured 54 local screenshots at 375×812, 768×1024 and 1440×900 in light and dark themes. Each combination includes populated, streaming, interrupted, citation, history, empty, upload, failed processing and course error states. The local manifest is `/tmp/campus-m5-shots/paths.txt`.

### M6 verification (`apps/web-vue`)

- Added lazy Flashcards, Quiz and Progress modes to the course workspace. Switching modes retains the current chat, deck and quiz. Course or account changes dispose of practice state and abort pending requests.
- Browse with the arrow keys and flip a focused card with Space. Rate a revealed due card with 1–4. The server supplies due counts, card versions and next review times. Repeating a failed rating reuses its request ID. Persistent scheduling depends on the optional review-state migration. Existing materials can be reviewed without generation, and both generation screens disclose Gemini use.
- Quiz answers use server grading and explanations. Standard and adaptive generation retain the existing endpoints. Adaptive practice displays the returned allocation or general fallback. The grade endpoint has no idempotency key, so a lost response blocks resubmission for that question in the current session and excludes its grade from the summary.
- Progress presents all-attempt totals, topic mastery, distinct first-attempt estimates, suggested topic review dates and current due-card counts. Independent requests allow partial results. The service exposes aggregate learning history and no chronological attempt feed.
- Lint, typecheck, all 16 unit tests and the Vite production build passed. Six synthetic practice cases and six M5 study regression cases passed in Chrome at 375×812, 768×1024 and 1440×900 in both themes. Coverage includes keyboard review, safe retry, duplicate submission guards, adaptive and general plans, five-question completion, pending account switches, partial failures and recovery.
- With the M5 loopback fixture build and Playwright settings, run `node --test tests/browser/practice.mjs` from `apps/web-vue`. Optional `STUDY_SHOTS` selects an existing screenshot directory. Captured and checked 108 PNGs across 18 states per viewport/theme combination. The local path manifest is `/tmp/campus-m6-shots/paths.txt`. All test data was synthetic.

### M7 verification (`apps/web-vue`)

- Migrated the public overview and all five anonymous deep links under `/engineering-lab`. Vue loads the four original `/lab/*.json` snapshots without credentials. Byte comparisons and report checks protect the recorded values. No benchmarks were rerun. The architecture explorer describes the reference React stack at `2698782`. The React app remains unchanged.
- Preserved the five ranking methods, synthetic passage replay, held-out SciFact results and both reranking regressions. The 20-candidate comparison uses its equal-weight RRF input. Vector controls cover four workloads, Pareto points, query plans, filtered recall, writes and concurrency. The 1M scale remains a projection. Queue and lifecycle simulations are separate from the measured OS-worker runs. Saturation charts distinguish the two admission policies and the separate health baseline.
- Passed lint, typecheck, 24 tests and the Vite production build. Chrome passed all 36 route, theme and viewport combinations at 375×812, 768×1024 and 1440×900. Checked interactive controls, keyboard access, skip links, snapshot retry, deep links, raw data and horizontal overflow with requests intercepted locally. Wide tables scroll within labeled regions. Adjusted contrast for links, selections and the shared public footer. The final axe WCAG 2.0/2.1 A and AA scans reported zero violations on initial route states. All 50 unique GitHub targets returned HTTP 200 to separate anonymous HEAD checks.
- Reproduce from `apps/web-vue` with `VITE_SUPABASE_URL= VITE_SUPABASE_ANON_KEY= VITE_AI_API_URL=/fixture npm run build`, then `LAB_AXE=../web/node_modules/axe-core/axe.min.js node --test tests/browser/lab.mjs` with Playwright available to Node. Optional `CHROME_BIN`, `LAB_DIST` and `LAB_SHOTS` select a local browser, build and existing screenshot directory. The 36 full-page PNGs are listed in `/tmp/campus-m7-shots/paths.txt`.

### M8 verification (`apps/web-vue` — Migration Parity, Performance & Release Audit)

- **Audit report & artifacts**: `docs/FRONTEND_MIGRATION_AUDIT.md`, `benchmarks/frontend_m8/{react_vs_vue_trials,pre_optimization_sample,summary,dependency_audit_summary}.json`, and 9 curated synthetic screenshots under `docs/screenshots/frappe-ui/`. `apps/web` remains preserved until preview deployment and live parity verification succeed.
- **Password recovery & isolation fixes**: extracted `shouldDetectSessionInUrl(pathname, hash)` in `src/lib/auth-flow.mjs` (used by `src/lib/supabase.ts` so the persistent client skips `/auth/reset-password` and any `type=recovery` fragment), keyed protected views by `authState.user?.id` (and `'recovery'`) in `src/App.vue`, made `applySession()` synchronous in `src/stores/auth.ts`, restricted `safeNext()` in `src/views/AuthView.vue` to `meta.requiresAuth` routes, and redirected `DashboardView.vue` immediately when `user?.id` clears. Noted the same recovery-fragment race still exists in legacy `apps/web/lib/supabase.ts`.
- **Optimizations verified**: deferred saved conversation history fetch until History opens (`StudyChat.vue`; course-open calls dropped from 2 to 1), and async-split all 5 Engineering Lab explorers (`LabView.vue`; overview JS dropped from `191,317 B` to `134,963 B` gz, `-29.5%`).
- **Controlled React vs Vue benchmark** (5 alternating trials each, Chromium `159.0.8154.113`, `1440×900`, loopback gzip, `50 ms` API delay): Vue shipped `-9.3%` gz (`-19.6%` raw) dashboard JS (`197.4 KB` vs `217.5 KB` gz), `-10.3%` gz lab overview JS (`131.8 KB` vs `146.9 KB`), and smaller incremental JS on 4 of 5 lab sub-routes (`3.7–7.5 KB` vs `9.6–28.6 KB`; `retrieval` `+21.4 KB` due to shared `Select`). React SSG delivered faster loopback dashboard readiness (`120.1/101.9 ms` vs `133.8/119.9 ms`) and lab sub-route paint (`45.7–57.7 ms` vs `56.8–74.2 ms`). Stream frames: 20/20 on both (`64.5/557.3 ms` React vs `74.2/574.6 ms` Vue).
- **Accessibility & contrast**: bumped subtle text in `LandingView.vue` and `ProductPreview.vue` to `--ink-gray-6`, achieving `0` axe WCAG 2.0/2.1 A/AA violations across all 6 `release.mjs` viewport×theme checks and all 36 `lab.mjs` checks.
- **Dependency security** (clean `npm ci`, no `npm audit fix --force`): `apps/web-vue` **0 advisories** (`386` pkgs); `apps/web` **20 advisories** (`1` low, `9` moderate, `8` high, `2` critical: `next` direct `16.2.6`, `cross-spawn` transitive).
- **Verification totals**: Vue `lint` (0 errors/warnings), `typecheck` (0 errors), `test` (24/24 passed), `build` (passed, `3.32s`; note `index-*.css` `388.54 kB` raw / `39.23 kB` gz follow-up opportunity); browser regressions `release.mjs` (7/7), `dashboard.mjs` (7/7), `study.mjs` (7/7), `practice.mjs` (7/7), `lab.mjs` (37/37) — **65/65 browser assertions passed**; React `test` (25/25) & `next build` (12/12 static pages); Express `tsc --noEmit` (passed); `ai-service` CI-safe pytest (123 passed, 18 skipped DB-gated, 1 warning). Live Supabase email, live Gemini, and production performance remain outside synthetic verification.
