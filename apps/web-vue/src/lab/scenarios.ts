type QueueScenarioId = "normal" | "idempotency" | "sigkill" | "dead_letter"
type LifecycleScenarioId = "atomic_replace" | "failed_stage" | "soft_delete" | "index_backfill"

interface QueueStep {
  title: string
  actor: string
  sqlRef: string
  status: string
  attempt: string
  leaseOwner: string
  stage: string
  chunks: string
  invariant: string
  note: string
  tone?: "normal" | "success" | "warn" | "danger"
}

interface QueueScenario {
  id: QueueScenarioId
  label: string
  summary: string
  steps: QueueStep[]
}

interface DocVersionRow {
  version: string
  status: "staging" | "ready" | "failed" | "superseded" | "deleted"
  active: boolean
  chunks: number
}

interface IndexVersionRow {
  name: string
  status: "building" | "ready" | "active" | "retired"
  isActive: boolean
  cursor: string
  backfilled: string
}

interface LifecycleStep {
  title: string
  sqlRef: string
  visibleToQueries: string
  note: string
  deletedAt?: string
  docVersions: DocVersionRow[]
  indexVersions: IndexVersionRow[]
  tone?: "normal" | "success" | "warn" | "danger"
}

interface LifecycleScenario {
  id: LifecycleScenarioId
  label: string
  summary: string
  steps: LifecycleStep[]
}

export const queueScenarios: QueueScenario[] = [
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
]

export const lifecycleScenarios: LifecycleScenario[] = [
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
]
