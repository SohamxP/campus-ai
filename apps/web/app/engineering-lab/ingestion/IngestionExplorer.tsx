"use client";
import { useState } from "react";
import raw from "@/public/lab/ingestion.json";

type QueueScenarioId = "normal" | "idempotency" | "sigkill" | "dead_letter";
type LifecycleScenarioId = "atomic_replace" | "failed_stage" | "soft_delete" | "index_backfill";

interface QueueStep {
  title: string;
  actor: string;
  sqlRef: string;
  status: string;
  attempt: string;
  leaseOwner: string;
  stage: string;
  chunks: string;
  invariant: string;
  note: string;
  tone?: "normal" | "success" | "warn" | "danger";
}

interface QueueScenario {
  id: QueueScenarioId;
  label: string;
  summary: string;
  steps: QueueStep[];
}

interface DocVersionRow {
  version: string;
  status: "staging" | "ready" | "failed" | "superseded" | "deleted";
  active: boolean;
  chunks: number;
}

interface IndexVersionRow {
  name: string;
  status: "building" | "ready" | "active" | "retired";
  isActive: boolean;
  cursor: string;
  backfilled: string;
}

interface LifecycleStep {
  title: string;
  sqlRef: string;
  visibleToQueries: string;
  note: string;
  deletedAt?: string;
  docVersions: DocVersionRow[];
  indexVersions: IndexVersionRow[];
  tone?: "normal" | "success" | "warn" | "danger";
}

interface LifecycleScenario {
  id: LifecycleScenarioId;
  label: string;
  summary: string;
  steps: LifecycleStep[];
}

const queueScenarios: QueueScenario[] = [
  {
    id: "normal",
    label: "Normal claim & complete",
    summary: "Single job enqueued, claimed with FOR UPDATE SKIP LOCKED, heartbeated, and atomically committed.",
    steps: [
      {
        title: "Enqueue job",
        actor: "API",
        sqlRef: "enqueue_job()",
        status: "pending",
        attempt: "0 / 3",
        leaseOwner: "—",
        stage: "queued (0%)",
        chunks: "0",
        invariant: "Unique idempotency_key stored",
        note: "Writes an ingestion_jobs row with SHA-256 idempotency_key computed from course_id, filename and payload_bytes.",
      },
      {
        title: "Claim with SKIP LOCKED",
        actor: "worker-a",
        sqlRef: "claim_next_job()",
        status: "running",
        attempt: "1 / 3",
        leaseOwner: "worker-a",
        stage: "claimed (0%)",
        chunks: "0",
        invariant: "Single worker owns lease",
        note: "Selects oldest pending job with available_at <= now() using FOR UPDATE SKIP LOCKED so sibling workers never block or double-claim.",
      },
      {
        title: "Heartbeat & stage progress",
        actor: "worker-a",
        sqlRef: "heartbeat_job()",
        status: "running",
        attempt: "1 / 3",
        leaseOwner: "worker-a",
        stage: "embedding (65%)",
        chunks: "0",
        invariant: "Lease extended while alive",
        note: "Renews lease_expires_at and updates progress_stage/progress_pct only when status = 'running' and lease_owner matches.",
      },
      {
        title: "Commit chunks & complete",
        actor: "worker-a",
        sqlRef: "write_chunks_and_complete_job()",
        status: "succeeded",
        attempt: "1 / 3",
        leaseOwner: "—",
        stage: "done (100%)",
        chunks: "2",
        invariant: "Atomic chunk + status commit",
        note: "Inserts chunks idempotently and transitions the job to succeeded in one transaction, clearing lease metadata.",
        tone: "success",
      },
    ],
  },
  {
    id: "idempotency",
    label: "Duplicate enqueue (idempotency)",
    summary: "Submitting the same document twice hits the UNIQUE(idempotency_key) constraint without duplicating jobs or chunks.",
    steps: [
      {
        title: "First upload enqueued",
        actor: "API",
        sqlRef: "enqueue_job()",
        status: "pending",
        attempt: "0 / 3",
        leaseOwner: "—",
        stage: "queued (0%)",
        chunks: "0",
        invariant: "1 job row created",
        note: "Stores SHA-256 key(course_id, filename, payload_bytes) under UNIQUE(idempotency_key) in ingestion_jobs.",
      },
      {
        title: "Duplicate upload arrives",
        actor: "API (retry)",
        sqlRef: "ON CONFLICT (idempotency_key)",
        status: "pending",
        attempt: "0 / 3",
        leaseOwner: "—",
        stage: "queued (0%)",
        chunks: "0",
        invariant: "deduplicated = true",
        note: "Constraint conflict returns the existing job_id immediately. No second job is queued and no redundant embedding work runs.",
        tone: "success",
      },
      {
        title: "Single execution completes",
        actor: "worker-a",
        sqlRef: "write_chunks_and_complete_job()",
        status: "succeeded",
        attempt: "1 / 3",
        leaseOwner: "—",
        stage: "done (100%)",
        chunks: "2",
        invariant: "0 duplicate chunks",
        note: "Partial unique indexes on document_chunks reinforce idempotency even if chunk writes are retried.",
        tone: "success",
      },
    ],
  },
  {
    id: "sigkill",
    label: "Worker SIGKILL & lease recovery",
    summary: "Models the crash-recovery path verified in eval_m5: an expired lease is reclaimed and a late stale writer is fenced out.",
    steps: [
      {
        title: "Worker A claims attempt 1",
        actor: "worker-a",
        sqlRef: "claim_next_job()",
        status: "running",
        attempt: "1 / 3",
        leaseOwner: "worker-a",
        stage: "claimed (0%)",
        chunks: "0",
        invariant: "lease_seconds = 0.5 (eval_m5)",
        note: "worker-a begins processing attempt 1 while holding an expiring lease.",
      },
      {
        title: "Worker A receives SIGKILL",
        actor: "worker-a (killed)",
        sqlRef: "process crash",
        status: "running",
        attempt: "1 / 3",
        leaseOwner: "worker-a",
        stage: "stale lease",
        chunks: "0",
        invariant: "No heartbeats arrive",
        note: "Process terminates abruptly without calling fail_or_retry_job(). Job stays running until lease_expires_at passes.",
        tone: "danger",
      },
      {
        title: "Expired lease reclaimed",
        actor: "sweeper",
        sqlRef: "reclaim_expired_leases()",
        status: "pending",
        attempt: "1 / 3",
        leaseOwner: "—",
        stage: "lease_reclaimed",
        chunks: "0",
        invariant: "attempt_count < max_attempts",
        note: "Because attempt 1 < max_attempts (3), the sweeper resets status to pending, clears lease_owner and sets available_at = now().",
        tone: "warn",
      },
      {
        title: "Worker B claims attempt 2",
        actor: "worker-b",
        sqlRef: "claim_next_job()",
        status: "running",
        attempt: "2 / 3",
        leaseOwner: "worker-b",
        stage: "claimed (0%)",
        chunks: "0",
        invariant: "New lease_owner fences A",
        note: "worker-b increments attempt_count to 2 and takes ownership via FOR UPDATE SKIP LOCKED.",
      },
      {
        title: "Stale write fenced out",
        actor: "worker-a (late)",
        sqlRef: "WHERE status='running' AND lease_owner='worker-a'",
        status: "running",
        attempt: "2 / 3",
        leaseOwner: "worker-b",
        stage: "embedding (70%)",
        chunks: "0",
        invariant: "0 rows updated by stale worker",
        note: "Any delayed heartbeat or completion from worker-a fails the lease_owner fencing predicate and cannot corrupt state.",
        tone: "warn",
      },
      {
        title: "Worker B commits cleanly",
        actor: "worker-b",
        sqlRef: "write_chunks_and_complete_job()",
        status: "succeeded",
        attempt: "2 / 3",
        leaseOwner: "—",
        stage: "done (100%)",
        chunks: "2",
        invariant: "0 duplicate chunks",
        note: "Matches recorded eval_m5 outcome: status succeeded, attempts 2, chunks_written 2, ~666.7 ms recovery from SIGKILL.",
        tone: "success",
      },
    ],
  },
  {
    id: "dead_letter",
    label: "Retry backoff → dead-letter",
    summary: "Repeated transient errors use full-jitter exponential backoff until max_attempts (3) moves the job to dead_letter.",
    steps: [
      {
        title: "Attempt 1 fails (transient error)",
        actor: "worker-a",
        sqlRef: "fail_or_retry_job()",
        status: "pending",
        attempt: "1 / 3",
        leaseOwner: "—",
        stage: "retry_scheduled",
        chunks: "0",
        invariant: "backoff ceiling = 0.5 s",
        note: "compute_backoff_seconds(attempt=1, base=0.5, max=30.0) picks full-jitter delay in [0, 0.5] s before re-entering pending.",
        tone: "warn",
      },
      {
        title: "Attempt 2 fails (transient error)",
        actor: "worker-b",
        sqlRef: "fail_or_retry_job()",
        status: "pending",
        attempt: "2 / 3",
        leaseOwner: "—",
        stage: "retry_scheduled",
        chunks: "0",
        invariant: "backoff ceiling = 1.0 s",
        note: "Full-jitter ceiling doubles to min(30, 0.5 * 2^1) = 1.0 s. Job remains inspectable with last_error recorded.",
        tone: "warn",
      },
      {
        title: "Attempt 3 exhausts retries",
        actor: "worker-a",
        sqlRef: "fail_or_retry_job()",
        status: "dead_letter",
        attempt: "3 / 3",
        leaseOwner: "—",
        stage: "failed",
        chunks: "0",
        invariant: "Isolated from active queue",
        note: "With attempt_count >= max_attempts, status becomes dead_letter and non-ready document status is marked failed so poison jobs never spin infinitely.",
        tone: "danger",
      },
    ],
  },
];

const lifecycleScenarios: LifecycleScenario[] = [
  {
    id: "atomic_replace",
    label: "Atomic document replacement",
    summary: "Readers keep seeing v1 until v2 is completely staged, embedded and flipped via documents.active_version_id.",
    steps: [
      {
        title: "Initial steady state",
        sqlRef: "retrieve_visible_chunks()",
        visibleToQueries: "v1 · index v1-minilm (2 chunks)",
        note: "Only rows matching documents.active_version_id = v1 and index_versions.is_active = true are visible.",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 2 }],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
      {
        title: "Create staging version v2",
        sqlRef: "create_staging_version()",
        visibleToQueries: "v1 · index v1-minilm (2 chunks)",
        note: "Replacement upload creates v2 in staging status. Partial unique index uq_document_chunks_versioned isolates v2 chunks from v1.",
        docVersions: [
          { version: "v1", status: "ready", active: true, chunks: 2 },
          { version: "v2", status: "staging", active: false, chunks: 0 },
        ],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
      {
        title: "Write v2 chunks off-line",
        sqlRef: "publish_version_chunks() (in tx)",
        visibleToQueries: "v1 · index v1-minilm (2 chunks)",
        note: "Workers embed and insert v2 chunks inside a transaction. Queries never see half-written v2 or a mix of v1 and v2.",
        docVersions: [
          { version: "v1", status: "ready", active: true, chunks: 2 },
          { version: "v2", status: "staging", active: false, chunks: 3 },
        ],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
      {
        title: "Atomic pointer swap",
        sqlRef: "UPDATE documents SET active_version_id = v2",
        visibleToQueries: "v2 · index v1-minilm (3 chunks)",
        note: "Single transaction marks v2 ready, marks v1 superseded and updates documents.active_version_id. Retrieval cache is invalidated.",
        tone: "success",
        docVersions: [
          { version: "v1", status: "superseded", active: false, chunks: 2 },
          { version: "v2", status: "ready", active: true, chunks: 3 },
        ],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "3" }],
      },
    ],
  },
  {
    id: "failed_stage",
    label: "Failed staging version",
    summary: "If replacement processing fails, the staged version is marked failed while v1 stays live and intact.",
    steps: [
      {
        title: "v2 enters staging",
        sqlRef: "create_staging_version()",
        visibleToQueries: "v1 · index v1-minilm (2 chunks)",
        note: "A new upload creates v2 while v1 continues serving all course queries.",
        docVersions: [
          { version: "v1", status: "ready", active: true, chunks: 2 },
          { version: "v2", status: "staging", active: false, chunks: 0 },
        ],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
      {
        title: "Extraction fails; stage aborted",
        sqlRef: "fail_staging_version()",
        visibleToQueries: "v1 · index v1-minilm (2 chunks)",
        note: "v2 is marked failed with active_version_id untouched. No stale deletion or broken answers occur.",
        tone: "warn",
        docVersions: [
          { version: "v1", status: "ready", active: true, chunks: 2 },
          { version: "v2", status: "failed", active: false, chunks: 0 },
        ],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
    ],
  },
  {
    id: "soft_delete",
    label: "Safe soft deletion",
    summary: "Deleting a document sets deleted_at and invalidates cache so queries immediately exclude it without mid-flight races.",
    steps: [
      {
        title: "Document active",
        sqlRef: "retrieve_visible_chunks()",
        visibleToQueries: "v1 · index v1-minilm (2 chunks)",
        deletedAt: "NULL",
        note: "Normal retrieval returns active chunks where documents.deleted_at IS NULL.",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 2 }],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
      {
        title: "Soft delete & cache invalidation",
        sqlRef: "soft_delete_document()",
        visibleToQueries: "0 chunks (document hidden)",
        deletedAt: "now()",
        note: "Marks documents.deleted_at = now(), transitions version status to deleted and calls retrieval_cache.invalidate_course(course_id).",
        tone: "danger",
        docVersions: [{ version: "v1", status: "deleted", active: false, chunks: 2 }],
        indexVersions: [{ name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "2" }],
      },
    ],
  },
  {
    id: "index_backfill",
    label: "Resumable backfill, switch & rollback",
    summary: "Blue-green index migration using backfill_cursor and the single-active partial unique index (idx_index_versions_single_active).",
    steps: [
      {
        title: "Register target index v2-next",
        sqlRef: "register_index_version()",
        visibleToQueries: "v1 · index v1-minilm",
        note: "Creates v2-next in building status with is_active = false while v1-minilm handles all traffic.",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 4 }],
        indexVersions: [
          { name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "4 / 4" },
          { name: "v2-next", status: "building", isActive: false, cursor: "NULL", backfilled: "0 / 4" },
        ],
      },
      {
        title: "Backfill batch 1 (resumable)",
        sqlRef: "run_resumable_backfill(batch=2)",
        visibleToQueries: "v1 · index v1-minilm",
        note: "Writes chunks for v2-next and persists backfill_cursor = chunk-002. If interrupted, the next run resumes from chunk-002.",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 4 }],
        indexVersions: [
          { name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "4 / 4" },
          { name: "v2-next", status: "building", isActive: false, cursor: "chunk-002", backfilled: "2 / 4" },
        ],
      },
      {
        title: "Backfill finishes → ready",
        sqlRef: "run_resumable_backfill(batch=2)",
        visibleToQueries: "v1 · index v1-minilm",
        note: "Remaining chunks complete and v2-next transitions to ready. Traffic is still served by v1-minilm.",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 4 }],
        indexVersions: [
          { name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "4 / 4" },
          { name: "v2-next", status: "ready", isActive: false, cursor: "chunk-004", backfilled: "4 / 4" },
        ],
      },
      {
        title: "Atomic switch to v2-next",
        sqlRef: "switch_active_index_version()",
        visibleToQueries: "v1 · index v2-next",
        note: "In one transaction, clears v1-minilm.is_active (retired) and activates v2-next. Unique index guarantees at most one active index.",
        tone: "success",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 4 }],
        indexVersions: [
          { name: "v1-minilm", status: "retired", isActive: false, cursor: "complete", backfilled: "4 / 4" },
          { name: "v2-next", status: "active", isActive: true, cursor: "chunk-004", backfilled: "4 / 4" },
        ],
      },
      {
        title: "Instant rollback to v1-minilm",
        sqlRef: "rollback_active_index_version()",
        visibleToQueries: "v1 · index v1-minilm",
        note: "Retained v1-minilm chunks allow instant rollback without re-embedding if quality or latency regresses.",
        tone: "warn",
        docVersions: [{ version: "v1", status: "ready", active: true, chunks: 4 }],
        indexVersions: [
          { name: "v1-minilm", status: "active", isActive: true, cursor: "complete", backfilled: "4 / 4" },
          { name: "v2-next", status: "retired", isActive: false, cursor: "chunk-004", backfilled: "4 / 4" },
        ],
      },
    ],
  },
];

const toneBorder: Record<string, string> = {
  normal: "border-[var(--border)] bg-[var(--panel)]",
  success: "border-[var(--success-border)] bg-[var(--success-bg)]",
  warn: "border-[var(--border-strong)] bg-[var(--subtle)]",
  danger: "border-[var(--danger-border)] bg-[var(--danger-bg)]",
};

const statusColor: Record<string, string> = {
  ready: "text-[var(--success)]",
  active: "text-[var(--success)] font-semibold",
  succeeded: "text-[var(--success)] font-semibold",
  staging: "text-[var(--accent)]",
  building: "text-[var(--accent)]",
  superseded: "text-[var(--muted)]",
  retired: "text-[var(--muted)]",
  failed: "text-[var(--danger)]",
  deleted: "text-[var(--danger)]",
  dead_letter: "text-[var(--danger)] font-semibold",
};

const selectStyle = "workspace-select max-w-full";
const heading = "text-xl font-semibold tracking-tight";

export default function IngestionExplorer() {
  const [queueScenarioId, setQueueScenarioId] = useState<QueueScenarioId>("sigkill");
  const [queueStepIdx, setQueueStepIdx] = useState<number>(0);

  const [lifecycleScenarioId, setLifecycleScenarioId] = useState<LifecycleScenarioId>("index_backfill");
  const [lifecycleStepIdx, setLifecycleStepIdx] = useState<number>(0);

  const qScenario = queueScenarios.find((s) => s.id === queueScenarioId)!;
  const qStep = qScenario.steps[Math.min(queueStepIdx, qScenario.steps.length - 1)];

  const lScenario = lifecycleScenarios.find((s) => s.id === lifecycleScenarioId)!;
  const lStep = lScenario.steps[Math.min(lifecycleStepIdx, lScenario.steps.length - 1)];

  const maxThroughput = Math.max(...raw.runs.map((r) => r.throughput_jobs_per_sec));
  const maxE2e = Math.max(...raw.runs.map((r) => r.end_to_end_ms.p95));

  return (
    <div className="space-y-10">
      <section aria-label="Evidence classification" className="rounded-md border border-[var(--border)] border-l-4 border-l-[var(--accent)] bg-[var(--subtle)] p-4">
        <div className="grid gap-3 text-xs leading-5 text-[var(--muted)] sm:grid-cols-2">
          <div>
            <span className="inline-block rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-0.5 text-[11px] font-medium text-[var(--foreground)]">
              Recorded · eval_m5
            </span>
            <p className="mt-1.5">{raw.workload[0].toUpperCase() + raw.workload.slice(1)}. Measures queue/DB coordination overhead only — not real PDF extraction or ML embedding throughput.</p>
          </div>
          <div>
            <span className="inline-block rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent)]">
              Deterministic simulation
            </span>
            <p className="mt-1.5">Interactive step-throughs modeling exact SQL predicates and state transitions in <code className="font-mono text-[11px]">queue.py</code> and <code className="font-mono text-[11px]">lifecycle.py</code>. No live DB or feature flags are modified.</p>
          </div>
        </div>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className={heading}>Queue throughput and SIGKILL recovery</h2>
          <span className="rounded border border-[var(--border)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted)]">
            Recorded · Local PostgreSQL 17
          </span>
        </div>

        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Recorded durable queue runs">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Worker topology</th>
                <th scope="col" className="px-2 py-2">Jobs / chunks</th>
                <th scope="col" className="px-2 py-2">Duplicates</th>
                <th scope="col" className="px-2 py-2">Throughput</th>
                <th scope="col" className="px-2 py-2">Queue lag p50 / p95</th>
                <th scope="col" className="px-2 py-2">Proc p50 / p95</th>
                <th scope="col" className="px-3 py-2">E2E p50 / p95</th>
              </tr>
            </thead>
            <tbody>
              {raw.runs.map((run) => (
                <tr key={run.workers} className="border-t border-[var(--border)]">
                  <th scope="row" className="px-3 py-2 text-left font-medium">
                    {run.workers} OS workers × {run.concurrency_per_worker}
                  </th>
                  <td className="px-2 py-2">{run.succeeded} / {run.total_chunks_written}</td>
                  <td className="px-2 py-2 font-semibold text-[var(--success)]">{run.duplicate_chunks}</td>
                  <td className="px-2 py-2 font-semibold">{run.throughput_jobs_per_sec.toFixed(2)} jobs/s</td>
                  <td className="px-2 py-2">{run.queue_lag_ms.p50.toFixed(1)} / {run.queue_lag_ms.p95.toFixed(1)} ms</td>
                  <td className="px-2 py-2">{run.processing_ms.p50.toFixed(1)} / {run.processing_ms.p95.toFixed(1)} ms</td>
                  <td className="px-3 py-2">{run.end_to_end_ms.p50.toFixed(1)} / {run.end_to_end_ms.p95.toFixed(1)} ms</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-3 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4 text-xs tabular-nums">
            <h3 className="text-sm font-semibold">Scaling from 2 to 4 OS workers</h3>
            {raw.runs.map((run) => (
              <div key={run.workers} className="space-y-1">
                <div className="flex justify-between">
                  <span>{run.workers} workers (wall incl. idle drain: {run.wall_seconds_incl_idle_drain} s)</span>
                  <span className="font-medium">{run.throughput_jobs_per_sec.toFixed(2)} jobs/s</span>
                </div>
                <div className="h-2 rounded bg-[var(--subtle)]">
                  <div
                    className="h-2 rounded bg-[var(--accent)]"
                    style={{ width: `${(run.throughput_jobs_per_sec / maxThroughput) * 100}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-[var(--muted)]">
                  <span>E2E p95</span>
                  <span>{run.end_to_end_ms.p95.toFixed(1)} ms</span>
                </div>
                <div className="h-1.5 rounded bg-[var(--subtle)]">
                  <div
                    className="h-1.5 rounded bg-[var(--warning)]"
                    style={{ width: `${(run.end_to_end_ms.p95 / maxE2e) * 100}%` }}
                  />
                </div>
              </div>
            ))}
          </div>

          <div className="space-y-3 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">Recorded SIGKILL crash recovery</h3>
              <span className="rounded bg-[var(--success-bg)] px-2 py-0.5 text-[11px] font-medium text-[var(--success)]">
                {raw.sigkill_recovery.status}
              </span>
            </div>
            <dl className="grid grid-cols-2 gap-2.5 text-xs tabular-nums">
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Lease timeout</dt>
                <dd className="mt-0.5 text-base font-semibold">{raw.sigkill_recovery.lease_seconds} s</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Recovery from SIGKILL</dt>
                <dd className="mt-0.5 text-base font-semibold">{raw.sigkill_recovery.approx_recovery_ms_from_sigkill} ms</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Total attempts</dt>
                <dd className="mt-0.5 font-semibold">{raw.sigkill_recovery.attempts}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Chunks committed</dt>
                <dd className="mt-0.5 font-semibold">{raw.sigkill_recovery.chunks_written} (0 duplicates)</dd>
              </div>
            </dl>
          </div>
        </div>

        <ul className="space-y-1 text-xs text-[var(--muted)] list-disc pl-5">
          {raw.limitations.map((item) => (
            <li key={item}>{item}</li>
          ))}
        </ul>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className={heading}>Queue claim, fencing and retry explorer</h2>
            <p className="mt-1 text-xs text-[var(--muted)]">{qScenario.summary}</p>
          </div>
          <span className="rounded border border-[var(--border)] bg-[var(--accent-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent)]">
            Deterministic simulation
          </span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--border)] bg-[var(--panel)] p-3 text-xs">
          <label className="flex items-center gap-2">
            <span className="text-[var(--muted)]">Scenario</span>
            <select
              className={selectStyle}
              value={queueScenarioId}
              onChange={(e) => {
                setQueueScenarioId(e.target.value as QueueScenarioId);
                setQueueStepIdx(0);
              }}
            >
              {queueScenarios.map((s) => (
                <option key={s.id} value={s.id}>{s.label}</option>
              ))}
            </select>
          </label>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="workspace-secondary !min-h-8 !py-1 !px-2.5 !text-xs"
              disabled={queueStepIdx === 0}
              onClick={() => setQueueStepIdx((i) => Math.max(0, i - 1))}
            >
              ← Prev
            </button>
            <span className="tabular-nums text-[var(--muted)]">
              Step {queueStepIdx + 1} / {qScenario.steps.length}
            </span>
            <button
              type="button"
              className="workspace-primary !min-h-8 !py-1 !px-2.5 !text-xs"
              disabled={queueStepIdx >= qScenario.steps.length - 1}
              onClick={() => setQueueStepIdx((i) => Math.min(qScenario.steps.length - 1, i + 1))}
            >
              Next →
            </button>
            <button
              type="button"
              className="workspace-secondary !min-h-8 !py-1 !px-2.5 !text-xs"
              onClick={() => setQueueStepIdx(0)}
            >
              Reset
            </button>
          </div>
        </div>

        <ol className="flex flex-wrap gap-1.5 text-xs" aria-label="Queue scenario steps">
          {qScenario.steps.map((s, i) => (
            <li key={s.title}>
              <button
                type="button"
                onClick={() => setQueueStepIdx(i)}
                aria-current={i === queueStepIdx ? "step" : undefined}
                className={`rounded border px-2.5 py-1 ${
                  i === queueStepIdx
                    ? "border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--panel)] text-[var(--muted)] hover:bg-[var(--hover)]"
                }`}
              >
                {i + 1}. {s.title}
              </button>
            </li>
          ))}
        </ol>

        <div className={`rounded-md border p-4 space-y-3 ${toneBorder[qStep.tone ?? "normal"]}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">{qStep.title}</h3>
              <p className="font-mono text-[11px] text-[var(--muted)]">{qStep.actor} · {qStep.sqlRef}</p>
            </div>
            <span className="rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-0.5 text-[11px] font-medium">
              {qStep.invariant}
            </span>
          </div>
          <p className="text-xs leading-5">{qStep.note}</p>
          <dl className="grid grid-cols-2 gap-2.5 text-xs tabular-nums sm:grid-cols-5">
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">status</dt>
              <dd className={`mt-0.5 font-mono ${statusColor[qStep.status] ?? ""}`}>{qStep.status}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">attempt_count</dt>
              <dd className="mt-0.5 font-mono font-semibold">{qStep.attempt}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">lease_owner</dt>
              <dd className="mt-0.5 font-mono">{qStep.leaseOwner}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">progress_stage</dt>
              <dd className="mt-0.5 font-mono">{qStep.stage}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">chunks_written</dt>
              <dd className="mt-0.5 font-mono font-semibold">{qStep.chunks}</dd>
            </div>
          </dl>
        </div>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className={heading}>Document versioning and index lifecycle</h2>
            <p className="mt-1 text-xs text-[var(--muted)]">{lScenario.summary}</p>
          </div>
          <span className="rounded border border-[var(--border)] bg-[var(--accent-soft)] px-2 py-0.5 text-[11px] font-medium text-[var(--accent)]">
            Deterministic simulation
          </span>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-[var(--border)] bg-[var(--panel)] p-3 text-xs">
          <label className="flex items-center gap-2">
            <span className="text-[var(--muted)]">Scenario</span>
            <select
              className={selectStyle}
              value={lifecycleScenarioId}
              onChange={(e) => {
                setLifecycleScenarioId(e.target.value as LifecycleScenarioId);
                setLifecycleStepIdx(0);
              }}
            >
              {lifecycleScenarios.map((s) => (
                <option key={s.id} value={s.id}>{s.label}</option>
              ))}
            </select>
          </label>
          <div className="flex items-center gap-2">
            <button
              type="button"
              className="workspace-secondary !min-h-8 !py-1 !px-2.5 !text-xs"
              disabled={lifecycleStepIdx === 0}
              onClick={() => setLifecycleStepIdx((i) => Math.max(0, i - 1))}
            >
              ← Prev
            </button>
            <span className="tabular-nums text-[var(--muted)]">
              Step {lifecycleStepIdx + 1} / {lScenario.steps.length}
            </span>
            <button
              type="button"
              className="workspace-primary !min-h-8 !py-1 !px-2.5 !text-xs"
              disabled={lifecycleStepIdx >= lScenario.steps.length - 1}
              onClick={() => setLifecycleStepIdx((i) => Math.min(lScenario.steps.length - 1, i + 1))}
            >
              Next →
            </button>
            <button
              type="button"
              className="workspace-secondary !min-h-8 !py-1 !px-2.5 !text-xs"
              onClick={() => setLifecycleStepIdx(0)}
            >
              Reset
            </button>
          </div>
        </div>

        <ol className="flex flex-wrap gap-1.5 text-xs" aria-label="Lifecycle scenario steps">
          {lScenario.steps.map((s, i) => (
            <li key={s.title}>
              <button
                type="button"
                onClick={() => setLifecycleStepIdx(i)}
                aria-current={i === lifecycleStepIdx ? "step" : undefined}
                className={`rounded border px-2.5 py-1 ${
                  i === lifecycleStepIdx
                    ? "border-[var(--accent)] bg-[var(--accent-soft)] font-semibold text-[var(--accent)]"
                    : "border-[var(--border)] bg-[var(--panel)] text-[var(--muted)] hover:bg-[var(--hover)]"
                }`}
              >
                {i + 1}. {s.title}
              </button>
            </li>
          ))}
        </ol>

        <div className={`rounded-md border p-4 space-y-4 ${toneBorder[lStep.tone ?? "normal"]}`}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold">{lStep.title}</h3>
              <p className="font-mono text-[11px] text-[var(--muted)]">{lStep.sqlRef}</p>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] px-2.5 py-1 text-[11px]">
              <span className="text-[var(--muted)]">Visible to queries: </span>
              <strong className="font-mono">{lStep.visibleToQueries}</strong>
            </div>
          </div>
          <p className="text-xs leading-5">{lStep.note}</p>

          <div className="grid gap-3 md:grid-cols-2">
            <div className="overflow-x-auto rounded border border-[var(--border)] bg-[var(--panel)]">
              <table className="w-full text-left text-xs tabular-nums">
                <thead className="bg-[var(--subtle)] text-[var(--muted)]">
                  <tr>
                    <th scope="col" className="px-3 py-1.5">document_versions</th>
                    <th scope="col" className="px-2 py-1.5">status</th>
                    <th scope="col" className="px-2 py-1.5">active</th>
                    <th scope="col" className="px-3 py-1.5 text-right">chunks</th>
                  </tr>
                </thead>
                <tbody>
                  {lStep.docVersions.map((dv) => (
                    <tr key={dv.version} className="border-t border-[var(--border)]">
                      <td className="px-3 py-1.5 font-mono font-medium">{dv.version}</td>
                      <td className={`px-2 py-1.5 font-mono ${statusColor[dv.status] ?? ""}`}>{dv.status}</td>
                      <td className="px-2 py-1.5 font-mono">{dv.active ? "true" : "false"}</td>
                      <td className="px-3 py-1.5 text-right">{dv.chunks}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {lStep.deletedAt && (
                <p className="border-t border-[var(--border)] px-3 py-1.5 font-mono text-[11px] text-[var(--muted)]">
                  documents.deleted_at = {lStep.deletedAt}
                </p>
              )}
            </div>

            <div className="overflow-x-auto rounded border border-[var(--border)] bg-[var(--panel)]">
              <table className="w-full text-left text-xs tabular-nums">
                <thead className="bg-[var(--subtle)] text-[var(--muted)]">
                  <tr>
                    <th scope="col" className="px-3 py-1.5">index_versions</th>
                    <th scope="col" className="px-2 py-1.5">status</th>
                    <th scope="col" className="px-2 py-1.5">is_active</th>
                    <th scope="col" className="px-2 py-1.5">cursor</th>
                    <th scope="col" className="px-3 py-1.5 text-right">backfilled</th>
                  </tr>
                </thead>
                <tbody>
                  {lStep.indexVersions.map((iv) => (
                    <tr key={iv.name} className="border-t border-[var(--border)]">
                      <td className="px-3 py-1.5 font-mono font-medium">{iv.name}</td>
                      <td className={`px-2 py-1.5 font-mono ${statusColor[iv.status] ?? ""}`}>{iv.status}</td>
                      <td className="px-2 py-1.5 font-mono">{iv.isActive ? "true" : "false"}</td>
                      <td className="px-2 py-1.5 font-mono text-[var(--muted)]">{iv.cursor}</td>
                      <td className="px-3 py-1.5 text-right">{iv.backfilled}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      </section>

      <section className="space-y-3">
        <h2 className={heading}>Database constraints and feature flag boundaries</h2>
        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Schema guardrails">
          <table className="w-full text-left text-xs">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2">Constraint / index</th>
                <th scope="col" className="px-3 py-2">Migration</th>
                <th scope="col" className="px-3 py-2">Guarantee</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)]">
              <tr>
                <td className="px-3 py-2 font-mono">UNIQUE (idempotency_key)</td>
                <td className="px-3 py-2 font-mono text-[var(--muted)]">002_ingestion_queue.sql</td>
                <td className="px-3 py-2">Prevents duplicate jobs on retried uploads.</td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-mono">idx_ingestion_jobs_claimable</td>
                <td className="px-3 py-2 font-mono text-[var(--muted)]">002_ingestion_queue.sql</td>
                <td className="px-3 py-2">Partial index on pending jobs ordered by available_at, created_at.</td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-mono">idx_ingestion_jobs_expired_lease</td>
                <td className="px-3 py-2 font-mono text-[var(--muted)]">002_ingestion_queue.sql</td>
                <td className="px-3 py-2">Fast sweeper lookups for crashed running workers.</td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-mono">idx_index_versions_single_active</td>
                <td className="px-3 py-2 font-mono text-[var(--muted)]">003_document_lifecycle.sql</td>
                <td className="px-3 py-2">Database-enforced cap of one active index version globally.</td>
              </tr>
              <tr>
                <td className="px-3 py-2 font-mono">uq_document_chunks_versioned</td>
                <td className="px-3 py-2 font-mono text-[var(--muted)]">003_document_lifecycle.sql</td>
                <td className="px-3 py-2">Isolates multi-version and dual-index backfill writes without duplicates.</td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="text-xs leading-5 text-[var(--muted)]">
          Authenticated API boundary: <code className="font-mono text-[11px]">POST /documents/&#123;id&#125;/replace</code> requires both <code className="font-mono text-[11px]">ingestion_mode=queue</code> and <code className="font-mono text-[11px]">lifecycle_enabled=true</code> (HTTP 409 otherwise). Job-progress and version-history GET endpoints are not exposed to the web client, so the authenticated course UI leaves live progress/version panels unchanged and no production feature flags are enabled.
        </p>
      </section>
    </div>
  );
}
