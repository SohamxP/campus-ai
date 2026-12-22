"use client";
import { useState } from "react";
import Link from "next/link";
import retrievalData from "@/public/lab/retrieval.json";
import vectorsData from "@/public/lab/vectors.json";
import ingestionData from "@/public/lab/ingestion.json";
import reliabilityData from "@/public/lab/reliability.json";

const repo = "https://github.com/SohamxP/campus-ai/blob/2337e6e";

type FlowId = "ingestion" | "qa" | "recovery" | "isolation";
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
  | "reliability";

interface ArchComponent {
  id: ComponentId;
  name: string;
  layer: "Client & API" | "AI & Processing" | "Data & Safety";
  status: "Default ON" | "Opt-in flag" | "Separate service";
  summary: string;
  responsibilities: string[];
  decisions: string[];
  files: string[];
}

interface FlowDef {
  id: FlowId;
  label: string;
  summary: string;
  components: ComponentId[];
  steps: { component: ComponentId; action: string; detail: string }[];
}

const components: ArchComponent[] = [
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
];

const componentMap = new Map<ComponentId, ArchComponent>(components.map((c) => [c.id, c]));

const flows: FlowDef[] = [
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
];

const featureFlags = [
  { flag: "DB_POOL_ENABLED", defaultVal: "true", status: "Default ON", note: "Bounded psycopg_pool (max_size=4, max_waiting=16)." },
  { flag: "AI_MAX_CONCURRENT / PER_USER", defaultVal: "4 / 1", status: "Default ON", note: "Caps concurrent ML/AI work globally and per user." },
  { flag: "MAX_IN_FLIGHT_REQUESTS", defaultVal: "32", status: "Default ON", note: "Global HTTP admission gate (429 + Retry-After: 5)." },
  { flag: "ENABLE_RERANKER", defaultVal: "true", status: "Default ON", note: "Cross-encoder enabled by default; SciFact regressed nDCG@10." },
  { flag: "INGESTION_MODE", defaultVal: "in_process", status: "Opt-in queue", note: "Set to \"queue\" to use PostgreSQL SKIP LOCKED workers." },
  { flag: "LIFECYCLE_ENABLED", defaultVal: "false", status: "Opt-in", note: "Enables versioned uploads, /replace, soft delete and index switching." },
  { flag: "ENFORCE_DB_RLS", defaultVal: "false", status: "Opt-in", note: "Requires NOBYPASSRLS role inheriting campusai_app." },
] as const;

const bestRrf = retrievalData.leaderboard.find((r) => r.name === "hybrid_rrf_tuned")!;
const rerank20 = retrievalData.leaderboard.find((r) => r.name === "hybrid_rerank_c20")!;
const hnsw17k = vectorsData.semantic.workloads[0].configs.find((c) => c.label === "hnsw_ef20")!;
const stress100kHnsw = vectorsData.synthetic.scales.find((s) => s.scale === 100000)!.configs.find((c) => c.label === "hnsw_ef100")!;
const queue4x2 = ingestionData.runs.find((r) => r.workers === 4)!;
const satOverload = reliabilityData.retrieval_unpooled.phases.find((p) => p.name === "overload_100rps")!;

const statusPill: Record<string, string> = {
  "Default ON": "bg-[var(--success-bg)] text-[var(--success)] border-[var(--success-border)]",
  "Opt-in flag": "bg-[var(--accent-soft)] text-[var(--accent)] border-[var(--border)]",
  "Separate service": "bg-[var(--subtle)] text-[var(--muted)] border-[var(--border)]",
};

const heading = "text-xl font-semibold tracking-tight";

export default function ArchitectureExplorer() {
  const [flowId, setFlowId] = useState<FlowId>("qa");
  const [selectedId, setSelectedId] = useState<ComponentId>("retrieval");

  const activeFlow = flows.find((f) => f.id === flowId)!;
  const flowSet = new Set<ComponentId>(activeFlow.components);
  const selected = componentMap.get(selectedId)!;

  const layers: ArchComponent["layer"][] = ["Client & API", "AI & Processing", "Data & Safety"];

  return (
    <div className="space-y-10">
      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className={heading}>Interactive system explorer</h2>
            <p className="mt-1 text-xs text-[var(--muted)]">Select a flow to highlight participating components, then click any component to inspect its responsibilities and source files.</p>
          </div>
          <label className="flex flex-wrap items-center gap-2 text-xs">
            <span className="text-[var(--muted)]">End-to-end flow</span>
            <select
              className="workspace-select max-w-full"
              value={flowId}
              onChange={(e) => {
                const next = e.target.value as FlowId;
                setFlowId(next);
                setSelectedId(flows.find((f) => f.id === next)!.components[0]);
              }}
            >
              {flows.map((f) => (
                <option key={f.id} value={f.id}>{f.label}</option>
              ))}
            </select>
          </label>
        </div>

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.45fr)_minmax(270px,1fr)]">
          <div className="space-y-4 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4">
            {layers.map((layer) => (
              <div key={layer} className="space-y-2">
                <h3 className="text-[11px] font-semibold uppercase tracking-wider text-[var(--muted)]">{layer}</h3>
                <div className="grid gap-2 sm:grid-cols-2">
                  {components
                    .filter((c) => c.layer === layer)
                    .map((c) => {
                      const inFlow = flowSet.has(c.id);
                      const isSelected = c.id === selected.id;
                      return (
                        <button
                          key={c.id}
                          type="button"
                          onClick={() => setSelectedId(c.id)}
                          aria-pressed={isSelected}
                          className={`rounded-md border p-3 text-left transition-colors ${
                            isSelected
                              ? "border-[var(--accent)] bg-[var(--accent-soft)]"
                              : inFlow
                              ? "border-[var(--border-strong)] bg-[var(--subtle)] hover:bg-[var(--hover)]"
                              : "border-[var(--border)] bg-[var(--panel)] opacity-45 hover:opacity-80"
                          }`}
                        >
                          <div className="flex flex-wrap items-center justify-between gap-1.5">
                            <span className="text-xs font-semibold text-[var(--foreground)]">{c.name}</span>
                            <span className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${statusPill[c.status]}`}>
                              {c.status}
                            </span>
                          </div>
                          <p className="mt-1 text-[11px] leading-4 text-[var(--muted)]">{c.summary}</p>
                        </button>
                      );
                    })}
                </div>
              </div>
            ))}
          </div>

          <aside aria-label="Component inspector" className="space-y-4 rounded-md border border-[var(--border)] bg-[var(--subtle)] p-4 text-xs">
            <div className="space-y-1">
              <span className={`inline-block rounded border px-2 py-0.5 text-[10px] font-medium ${statusPill[selected.status]}`}>
                {selected.status}
              </span>
              <h3 className="text-base font-semibold tracking-tight">{selected.name}</h3>
              <p className="leading-5 text-[var(--muted)]">{selected.summary}</p>
            </div>
            <div>
              <h4 className="font-semibold">Responsibilities</h4>
              <ul className="mt-1 list-disc space-y-1 pl-4 leading-5 text-[var(--muted)]">
                {selected.responsibilities.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
            <div>
              <h4 className="font-semibold">Key decisions &amp; trade-offs</h4>
              <ul className="mt-1 list-disc space-y-1 pl-4 leading-5 text-[var(--muted)]">
                {selected.decisions.map((item) => <li key={item}>{item}</li>)}
              </ul>
            </div>
            <div>
              <h4 className="font-semibold">Source files</h4>
              <ul className="mt-1 space-y-1">
                {selected.files.map((file) => (
                  <li key={file}>
                    <a className="lab-link font-mono text-[11px]" href={`${repo}/${file}`}>{file} ↗</a>
                  </li>
                ))}
              </ul>
            </div>
          </aside>
        </div>

        <div className="rounded-md border border-[var(--border)] bg-[var(--panel)] p-4 space-y-3">
          <div>
            <h3 className="text-sm font-semibold">Flow trace: {activeFlow.label}</h3>
            <p className="text-xs text-[var(--muted)]">{activeFlow.summary}</p>
          </div>
          <ol className="grid gap-2 text-xs sm:grid-cols-2 lg:grid-cols-3">
            {activeFlow.steps.map((s, i) => (
              <li key={`${activeFlow.id}-${i}`} className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2.5">
                <button
                  type="button"
                  onClick={() => setSelectedId(s.component)}
                  className="text-left font-semibold hover:underline"
                >
                  {i + 1}. {s.action}
                </button>
                <p className="mt-0.5 font-mono text-[10.5px] text-[var(--accent)]">{componentMap.get(s.component)!.name}</p>
                <p className="mt-1 leading-4 text-[var(--muted)]">{s.detail}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section className="space-y-4">
        <h2 className={heading}>Concise engineering case study</h2>
        <div className="grid gap-4 md:grid-cols-2 text-xs">
          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4">
            <h3 className="text-sm font-semibold">Measured results (local single-machine)</h3>
            <ul className="space-y-2 leading-5 text-[var(--muted)] tabular-nums">
              <li>
                <Link className="lab-link font-medium" href="/engineering-lab/retrieval">Retrieval:</Link>{" "}
                <code className="font-mono">hybrid_rrf_tuned</code> reached nDCG@10 <strong className="text-[var(--foreground)]">{bestRrf.ndcg_at_k[10].toFixed(4)}</strong> (p95 {bestRrf.latency_ms.p95.toFixed(2)} ms) on 300 held-out SciFact queries.
              </li>
              <li>
                <Link className="lab-link font-medium" href="/engineering-lab/vectors">Vector search:</Link>{" "}
                <code className="font-mono">hnsw_ef20</code> hit <strong className="text-[var(--foreground)]">{hnsw17k.recall10_vs_exact.toFixed(4)}</strong> ANN Recall@10 at {hnsw17k.latency_ms.p95.toFixed(3)} ms p95 on 17,135 real passages.
              </li>
              <li>
                <Link className="lab-link font-medium" href="/engineering-lab/ingestion">Durable queue:</Link>{" "}
                4×2 synthetic OS workers sustained <strong className="text-[var(--foreground)]">{queue4x2.throughput_jobs_per_sec.toFixed(2)} jobs/s</strong> with 0 duplicate chunks and SIGKILL recovery in {ingestionData.sigkill_recovery.approx_recovery_ms_from_sigkill} ms.
              </li>
              <li>
                <Link className="lab-link font-medium" href="/engineering-lab/reliability">Saturation:</Link>{" "}
                100 RPS overload shed <strong className="text-[var(--foreground)]">{satOverload.shed_429}</strong> requests cleanly via HTTP 429 with {satOverload.errors_5xx_or_timeout} 5xx errors and recovered cleanly at 10 RPS.
              </li>
            </ul>
          </div>

          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4">
            <h3 className="text-sm font-semibold">Rejected approaches &amp; negative results</h3>
            <ul className="space-y-2 leading-5 text-[var(--muted)] tabular-nums">
              <li>
                <strong className="text-[var(--foreground)]">Cross-encoder reranking on SciFact:</strong>{" "}
                <code className="font-mono">hybrid_rerank_c20</code> dropped nDCG@10 from {bestRrf.ndcg_at_k[10].toFixed(4)} to {rerank20.ndcg_at_k[10].toFixed(4)} at {rerank20.latency_ms.p95.toFixed(1)} ms p95.
              </li>
              <li>
                <strong className="text-[var(--foreground)]">Uniform-on-S³⁸³ stress vectors:</strong>{" "}
                High-dimensional isotropic noise collapsed <code className="font-mono">hnsw_ef100</code> Recall@10 to {stress100kHnsw.recall10_vs_exact.toFixed(3)} at 100K; preserved as worst-case baseline.
              </li>
              <li>
                <strong className="text-[var(--foreground)]">External queue broker (Redis/Kafka):</strong>{" "}
                Avoided to keep deployment topology minimal and stay within 16 GB unified memory; PostgreSQL <code className="font-mono">SKIP LOCKED</code> covers CampusAI&apos;s scale.
              </li>
              <li>
                <strong className="text-[var(--foreground)]">1M-vector benchmark:</strong>{" "}
                Not executed due to passive-cooling memory budget (projected heap 1.57 GB + HNSW 1.95 GB).
              </li>
            </ul>
          </div>
        </div>
      </section>

      <section className="space-y-3">
        <h2 className={heading}>Implemented vs default-enabled features</h2>
        <p className="text-xs leading-5 text-[var(--muted)]">
          Source of truth: <code className="font-mono text-[11px]">ai-service/app/core_config.py</code>. New distributed queue, versioning and DB-layer RLS capabilities are implemented and locally tested, but default to opt-in so unmigrated deployments stay safe.
        </p>
        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Feature flag defaults">
          <table className="w-full text-left text-xs">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2">Setting</th>
                <th scope="col" className="px-3 py-2">Default</th>
                <th scope="col" className="px-3 py-2">Rollout state</th>
                <th scope="col" className="px-3 py-2">Behavior</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              {featureFlags.map((row) => (
                <tr key={row.flag}>
                  <td className="px-3 py-2 font-mono font-medium">{row.flag}</td>
                  <td className="px-3 py-2 font-mono">{row.defaultVal}</td>
                  <td className="px-3 py-2">{row.status}</td>
                  <td className="px-3 py-2 text-[var(--muted)]">{row.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs leading-5 text-[var(--muted)]">
          Note on doc drift found during code verification: <code className="font-mono text-[11px]">MIGRATION_AND_ROLLOUT.md</code> still lists <code className="font-mono text-[11px]">Retry-After: 1</code> and unpooled RLS connections, whereas the current implementation emits <code className="font-mono text-[11px]">Retry-After: 5</code> and supports RLS with <code className="font-mono text-[11px]">psycopg_pool.ConnectionPool</code>.
        </p>
      </section>

      <section className="rounded-md border border-dashed border-[var(--border-strong)] bg-[var(--subtle)] p-4 text-xs leading-5 text-[var(--muted)]">
        <h2 className="text-sm font-semibold text-[var(--foreground)]">Current scope &amp; limitations</h2>
        <ul className="mt-2 list-disc space-y-1 pl-4">
          <li>All benchmarks ran on a single Apple M4 MacBook Air (16 GB unified memory, loopback network, offline cached models, $0.00 paid API spend). They do not represent multi-node production throughput or latency.</li>
          <li>Answer quality and abstention checks (<code className="font-mono text-[11px]">eval_m7</code>) used deterministic simulated/extractive output, not paid LLM evaluation or human review.</li>
          <li>Background workers in <code className="font-mono text-[11px]">eval_m5</code> and <code className="font-mono text-[11px]">eval_m8b*</code> ran a zero-ML synthetic processor; real PDF extraction and embedding remain CPU/model-bound.</li>
          <li>Connection pool acquisition wait time was not instrumented separately from end-to-end retrieval latency.</li>
        </ul>
      </section>
    </div>
  );
}
