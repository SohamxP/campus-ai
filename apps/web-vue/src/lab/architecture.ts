type FlowId = "ingestion" | "qa" | "recovery" | "isolation"
type ComponentId =
  | "web"
  | "backend"
  | "api"
  | "auth"
  | "postgres"
  | "workers"
  | "retrieval"
  | "generation"
  | "lifecycle"
  | "reliability"

interface ArchComponent {
  id: ComponentId
  name: string
  layer: "Client & API" | "AI & Processing" | "Data & Safety"
  status: "Default ON" | "Opt-in flag" | "Separate service"
  summary: string
  responsibilities: string[]
  decisions: string[]
  files: string[]
}

interface FlowDef {
  id: FlowId
  label: string
  summary: string
  components: ComponentId[]
  steps: { component: ComponentId; action: string; detail: string }[]
}

export const components: ArchComponent[] = [
  {
    id: "web",
    name: "Next.js Web App",
    layer: "Client & API",
    status: "Default ON",
    summary: "React 19 + Next.js 16 student workspace and public Engineering Lab.",
    responsibilities: [
      "Course dashboard, materials, study modes, SSE answer streaming and citation dialogs.",
      "Public Engineering Lab backed by verbatim benchmark snapshots (no private data or paid calls).",
    ],
    decisions: [
      "Reuses existing CSS tokens and inline SVGs without adding charting dependencies or changing frameworks.",
      "Keeps live ingestion progress/version UI untouched until corresponding GET endpoints and flags are enabled.",
    ],
    files: [
      "apps/web/app/engineering-lab/page.tsx",
      "apps/web/components/CourseConversation.tsx",
      "apps/web/components/ConversationAnswer.tsx",
      "apps/web/lib/api.ts",
    ],
  },
  {
    id: "backend",
    name: "Express Campus API",
    layer: "Client & API",
    status: "Separate service",
    summary: "Node/Express API handling campus auth, events, marketplace and AI proxy routes.",
    responsibilities: [
      "Exposes /api/auth, /api/events, /api/marketplace, /api/ai and /api/health.",
      "Applies 1 MB JSON body limit and CORS middleware.",
    ],
    decisions: [
      "Kept independent from Python ML dependencies so campus CRUD stays lightweight.",
      "Duplicate \"dependencies\" key in backend/package.json was fixed during the backend audit.",
    ],
    files: [
      "backend/src/server.ts",
      "backend/src/routes/aiRoutes.ts",
      "backend/package.json",
    ],
  },
  {
    id: "api",
    name: "FastAPI AI Service",
    layer: "Client & API",
    status: "Default ON",
    summary: "HTTP boundary for courses, document uploads, retrieval, Q&A streaming and study tools.",
    responsibilities: [
      "Routes courses, documents, query, study, health (/health, /health/ready) and aggregate /metrics.",
      "Propagates X-Trace-ID, enforces global in-flight limit (HTTP 429 + Retry-After: 5) and maps DB/API failures to 503.",
    ],
    decisions: [
      "Skips admission limiting on /health* and /metrics so probes stay responsive during overload.",
      "Gracefully shuts down the connection pool and clears query embedding cache in FastAPI lifespan.",
    ],
    files: [
      "ai-service/app/main.py",
      "ai-service/app/api/documents.py",
      "ai-service/app/api/query.py",
      "ai-service/app/api/health.py",
    ],
  },
  {
    id: "auth",
    name: "Auth & Authorization",
    layer: "Client & API",
    status: "Default ON",
    summary: "RS256/ES256 JWT verification plus course-ownership checks returning 404 on mismatch.",
    responsibilities: [
      "Verifies Supabase JWKS bearer tokens via get_current_user_id.",
      "Enforces course ownership via require_course_owner and sets tenant_user_id_var for DB RLS.",
    ],
    decisions: [
      "Returns HTTP 404 instead of 403 on cross-tenant access to avoid resource existence disclosure.",
      "Sets ContextVar inside sync route/dependency entrypoints after catching FastAPI threadpool propagation drops.",
    ],
    files: [
      "ai-service/app/auth/dependencies.py",
      "ai-service/app/auth/authorization.py",
    ],
  },
  {
    id: "retrieval",
    name: "Hybrid Retrieval & Reranker",
    layer: "AI & Processing",
    status: "Default ON",
    summary: "Vector + PostgreSQL FTS merged via RRF, with optional local cross-encoder reranking.",
    responsibilities: [
      "Encodes queries with cached local all-MiniLM-L6-v2 (384d) behind _local_model_lock.",
      "Combines pgvector cosine similarity and stored content_tsv GIN FTS via Reciprocal Rank Fusion.",
    ],
    decisions: [
      "Thread-safe _local_model_lock eliminated concurrent SentenceTransformer crashes and cut 10 RPS p95 from ~360 ms to ~69 ms.",
      "ENABLE_RERANKER defaults to true for legacy parity; SciFact test showed ms-marco-MiniLM-L-6-v2 regressed nDCG@10 (0.7080 → 0.6886) at ~20× latency.",
    ],
    files: [
      "ai-service/app/db/retrieval_repository.py",
      "ai-service/app/services/embedding_service.py",
      "ai-service/app/services/reranker_service.py",
    ],
  },
  {
    id: "generation",
    name: "Generation & SSE Streaming",
    layer: "AI & Processing",
    status: "Default ON",
    summary: "Prompt-fenced grounded answer synthesis with citation validation and SSE delivery.",
    responsibilities: [
      "Streams status stages, answer deltas, completion blocks and structured errors over SSE.",
      "Escapes prompt boundary tags and strips fabricated [Source N] markers.",
    ],
    decisions: [
      "Supports extractive fallback and free-tier quota guards without requiring paid API spend in tests.",
      "Automated citation/abstention checks in eval_m7 are simulated/extractive — not paid LLM or human review.",
    ],
    files: [
      "ai-service/app/services/generation_service.py",
      "ai-service/app/services/streaming_service.py",
      "ai-service/app/services/answer_blocks.py",
    ],
  },
  {
    id: "workers",
    name: "Durable Ingestion Workers",
    layer: "AI & Processing",
    status: "Opt-in flag",
    summary: "Independent OS worker processes claiming jobs from PostgreSQL via SKIP LOCKED.",
    responsibilities: [
      "Claims pending jobs, renews leases via heartbeats, extracts/chunks/embeds PDFs and writes chunks atomically.",
      "Reclaims expired leases and moves jobs exhausting max_attempts (3) to dead_letter.",
    ],
    decisions: [
      "PostgreSQL queue avoids Redis/Kafka operational and memory overhead on 16 GB unified RAM.",
      "Requires INGESTION_MODE=queue (default remains in_process for backward compatibility).",
    ],
    files: [
      "ai-service/app/worker/queue.py",
      "ai-service/app/worker/runner.py",
      "ai-service/sql/002_ingestion_queue.sql",
    ],
  },
  {
    id: "lifecycle",
    name: "Document & Index Lifecycle",
    layer: "Data & Safety",
    status: "Opt-in flag",
    summary: "Versioned document publication, soft deletes, resumable backfill and atomic index switches.",
    responsibilities: [
      "Stages replacement uploads off-line while queries keep reading active_version_id.",
      "Supports cursor-checkpointed backfill, single-active index swaps and instant rollback.",
    ],
    decisions: [
      "Partial unique indexes let legacy unversioned rows and multi-version blue-green writes coexist cleanly.",
      "Requires LIFECYCLE_ENABLED=true (default false); /documents/{id}/replace returns HTTP 409 otherwise.",
    ],
    files: [
      "ai-service/app/db/lifecycle.py",
      "ai-service/sql/003_document_lifecycle.sql",
      "ai-service/sql/004_queue_lifecycle_link.sql",
    ],
  },
  {
    id: "reliability",
    name: "Pooling, Admission & Cache Epochs",
    layer: "Data & Safety",
    status: "Default ON",
    summary: "Bounded psycopg_pool, per-user concurrency caps and cross-process cache invalidation.",
    responsibilities: [
      "Manages lazy ConnectionPool (max_size=4, max_waiting=16, timeout=10 s, check_connection).",
      "Tracks course_cache_epochs so mutations in another process purge stale cached entries.",
    ],
    decisions: [
      "Disables server-side prepared statements (prepare_threshold=None) for transaction-mode pooler compatibility.",
      "Clears session-level app.current_user_id GUC on pool return as defense-in-depth.",
    ],
    files: [
      "ai-service/app/db/database.py",
      "ai-service/app/reliability.py",
      "ai-service/sql/006_cache_epochs.sql",
    ],
  },
  {
    id: "postgres",
    name: "PostgreSQL 17 + pgvector",
    layer: "Data & Safety",
    status: "Default ON",
    summary: "Single source of truth for vectors, FTS, queues, versions, cache epochs and RLS.",
    responsibilities: [
      "Stores vector(384) embeddings, generated tsvector GIN index, ingestion_jobs and version metadata.",
      "Enforces FORCE ROW LEVEL SECURITY for non-superuser NOBYPASSRLS role campusai_app (when ENFORCE_DB_RLS=true).",
    ],
    decisions: [
      "Migrations 001–006 are strictly additive so legacy deployments keep working when flags remain off.",
      "Tested locally on PostgreSQL 17.10 + pgvector 1.0.0; 1M-vector build capped safely at 100K.",
    ],
    files: [
      "ai-service/sql/001_ai_schema.sql",
      "ai-service/sql/005_rls_and_runtime_reliability.sql",
    ],
  },
]

export const componentMap = new Map<ComponentId, ArchComponent>(components.map((c) => [c.id, c]))

export const flows: FlowDef[] = [
  {
    id: "ingestion",
    label: "Upload, queue & atomic publish",
    summary: "Durable ingestion path when INGESTION_MODE=queue and LIFECYCLE_ENABLED=true.",
    components: ["web", "api", "auth", "lifecycle", "workers", "postgres", "reliability"],
    steps: [
      { component: "web", action: "Upload PDF", detail: "Student uploads or replaces a course PDF via the authenticated workspace." },
      { component: "auth", action: "Verify JWT & owner", detail: "Checks RS256/ES256 token and course ownership (404 on mismatch)." },
      { component: "lifecycle", action: "Create staging v2", detail: "Allocates a staging document_versions row while queries still read v1." },
      { component: "workers", action: "Enqueue & claim", detail: "Writes idempotent ingestion_jobs row; OS worker claims via FOR UPDATE SKIP LOCKED." },
      { component: "workers", action: "Extract, chunk & embed", detail: "PDF pages → chunks → 384d all-MiniLM-L6-v2 embeddings with lease heartbeats." },
      { component: "postgres", action: "Atomic swap + epoch bump", detail: "Commits chunks, flips active_version_id, supersedes v1 and invalidates cache epoch." },
    ],
  },
  {
    id: "qa",
    label: "Question, hybrid retrieval & citations",
    summary: "Authenticated streaming Q&A path with grounded passage citations.",
    components: ["web", "api", "auth", "reliability", "retrieval", "postgres", "generation"],
    steps: [
      { component: "web", action: "Submit question", detail: "Opens streaming POST /conversation/stream request with bearer token." },
      { component: "api", action: "Admission gate", detail: "Assigns X-Trace-ID and checks global/per-user limits (clean HTTP 429 on overload)." },
      { component: "auth", action: "Scope tenant", detail: "Verifies JWT and sets transaction-local app.current_user_id after ownership check." },
      { component: "retrieval", action: "Hybrid RRF search", detail: "Encodes query behind _local_model_lock; fuses pgvector cosine + GIN FTS via RRF." },
      { component: "retrieval", action: "Optional rerank", detail: "Cross-encoder runs when ENABLE_RERANKER=true (SciFact showed negative nDCG trade-off)." },
      { component: "generation", action: "Stream fenced answer", detail: "Escapes tags, strips invalid [Source N] markers and streams SSE deltas + source IDs." },
      { component: "web", action: "Inspect source excerpt", detail: "Clicking an inline citation fetches the course-scoped PDF excerpt dialog." },
    ],
  },
  {
    id: "recovery",
    label: "Worker SIGKILL & DB recovery",
    summary: "Failure containment across worker crashes and terminated PostgreSQL connections.",
    components: ["workers", "postgres", "reliability", "api"],
    steps: [
      { component: "workers", action: "Worker crashes", detail: "Process dies mid-job (SIGKILL) without updating status; lease expires." },
      { component: "postgres", action: "Reclaim lease", detail: "reclaim_expired_leases() requeues pending jobs (or moves exhausted retries to dead_letter)." },
      { component: "workers", action: "Rescue & fence stale write", detail: "Worker 2 claims attempt 2; any late write from Worker 1 fails lease_owner check." },
      { component: "postgres", action: "Backend terminated", detail: "Active connections killed (pg_terminate_backend: 2 live backends in eval_m8b_pooled)." },
      { component: "reliability", action: "Pool check & 503 mapping", detail: "ConnectionPool.check_connection replaces broken sockets; transient errors return HTTP 503." },
      { component: "api", action: "Traffic resumes", detail: "Subsequent queries recover to HTTP 200 without leaking in-flight counters." },
    ],
  },
  {
    id: "isolation",
    label: "Tenant isolation & RLS",
    summary: "Defense-in-depth enforcement across HTTP authorization and PostgreSQL policies.",
    components: ["web", "auth", "reliability", "postgres"],
    steps: [
      { component: "web", action: "Send bearer JWT", detail: "Client attaches Supabase access token; no tenant IDs are trusted from request body." },
      { component: "auth", action: "App-layer ownership", detail: "require_course_owner verifies course belongs to token user_id (404 on cross-tenant)." },
      { component: "reliability", action: "Transaction-local GUC", detail: "Pooled checkout executes set_config('app.current_user_id', uid, true)." },
      { component: "postgres", action: "FORCE RLS enforcement", detail: "Non-superuser campusai_app (NOBYPASSRLS) enforces policies on all 6 tenant tables." },
      { component: "reliability", action: "Reset on return", detail: "Clears session-level app.current_user_id before returning socket to pool." },
    ],
  },
]

export const featureFlags = [
  { flag: "DB_POOL_ENABLED", defaultVal: "true", status: "Default ON", note: "Bounded psycopg_pool (max_size=4, max_waiting=16)." },
  { flag: "AI_MAX_CONCURRENT / PER_USER", defaultVal: "4 / 1", status: "Default ON", note: "Caps concurrent ML/AI work globally and per user." },
  { flag: "MAX_IN_FLIGHT_REQUESTS", defaultVal: "32", status: "Default ON", note: "Global HTTP admission gate (429 + Retry-After: 5)." },
  { flag: "ENABLE_RERANKER", defaultVal: "true", status: "Default ON", note: "Cross-encoder enabled by default; SciFact regressed nDCG@10." },
  { flag: "INGESTION_MODE", defaultVal: "in_process", status: "Opt-in queue", note: "Set to \"queue\" to use PostgreSQL SKIP LOCKED workers." },
  { flag: "LIFECYCLE_ENABLED", defaultVal: "false", status: "Opt-in", note: "Enables versioned uploads, /replace, soft delete and index switching." },
  { flag: "ENFORCE_DB_RLS", defaultVal: "false", status: "Opt-in", note: "Requires NOBYPASSRLS role inheriting campusai_app." },
] as const
