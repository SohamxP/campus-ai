# CampusAI Retrieval & Distributed Systems Case Study

Upgrade of CampusAI from an in-process prototype RAG service into a benchmarked,
versioned, tenant-isolated retrieval and durable ingestion platform.

> **Scope & Honesty Note:** All benchmarks were executed on a single Apple M4
> MacBook Air (16 GB unified memory, passive cooling) against isolated local
> PostgreSQL 17.10 + `pgvector 1.0.0` and offline cached HuggingFace models
> (`$0.00` API spend). None of these figures represent multi-node production
> internet scale or paid LLM human-verified quality.

## Architecture

```mermaid
flowchart LR
    Web["Next.js Web App"] --> API["FastAPI AI Service\n(trace IDs, 429 limiter, /metrics)"]
    API --> Auth["RS256/ES256 JWT + Course Ownership"]
    Auth --> PG[("PostgreSQL 17 + pgvector 1.0.0\ncampusai_app (NOBYPASSRLS + FORCE RLS)")]
    API --> Queue["ingestion_jobs\n(SKIP LOCKED, idempotency, DLQ)"]
    Queue --> W1["Worker Process 1\n(leases + heartbeats)"]
    Queue --> W2["Worker Process 2\n(fenced atomic publish)"]
    W1 --> PG
    W2 --> PG
    PG --> Ret["Versioned Hybrid Retrieval\n(active_version_id + index_version_id)"]
    Ret --> Gen["Prompt-Fenced Grounded Generation\n(tag escape + citation stripping)"]
```

## Ingestion Lifecycle & Crash-Recovery Sequence

```mermaid
sequenceDiagram
    participant Client
    participant API as FastAPI API
    participant DB as PostgreSQL 17
    participant W1 as Worker 1 (crashes)
    participant W2 as Worker 2 (rescuer)

    Client->>API: POST /documents/{id}/replace
    API->>DB: Create staging document_version (v2) + enqueue job
    Note over DB: Retrieval continues serving ONLY v1
    W1->>DB: Claim job (FOR UPDATE SKIP LOCKED, lease=30s)
    W1--xW1: SIGKILL mid-processing
    W2->>DB: Reclaim expired lease (attempt_count += 1)
    W2->>DB: Verify lease_owner fencing + doc not deleted
    W2->>DB: Atomic txn: write v2 chunks, supersede v1, flip active_version_id
    Note over DB: Stale W1 writes rejected; zero duplicate chunks
```

## 1. Metric Audit & Evaluation Suite (Milestones 1–2)

- **Bug fixed**: Legacy `evaluate_retrieval.py` implemented binary presence (`any(...)`) under the name `recall_at_k` (actually **Hit@k**). Historical figures in [results.txt](../ai-service/evaluation/results.txt) were preserved verbatim and relabeled as `Hit@k`, noting missing source PDFs.
- **Benchmark suite** ([DATASET_CARD.md](../benchmarks/datasets/DATASET_CARD.md)): **570 labeled queries** (`235 dev / 335 test`, `0` overlap):
  - `beir_scifact`: `5,183` abstracts, `200 dev / 300 test`, human-annotated (Wadden et al., 2020; CC BY-NC 4.0, fetched via SHA-256-verified script).
  - `campus_synthetic`: `36` docs across 4 courses, 7 archetypes (`multi_passage`, `hard_negative`, `paraphrase`, `exact_term`, `table`, `multi_hop`, `unanswerable`), `35 dev / 35 test` (`author_synthetic_unverified`, CC0).

## 2. Retrieval & Ranking Leaderboard (Milestone 3)

Raw evidence: [retrieval_optimization_report.json](../benchmarks/eval_m3/retrieval_optimization_report.json) · Plot: [pareto_scifact_test.svg](../benchmarks/eval_m3/pareto_scifact_test.svg)

All hyperparameters tuned strictly on `beir_scifact/dev` (`n=200`); evaluated once on held-out `beir_scifact/test` (`n=300`, CPU, peak RSS `1,203 MB`, `$0.00` cost):

| System | Hit@5 | Recall@5 | nDCG@10 | MRR@10 | p50 (ms) | p95 (ms) | QPS | Pareto? |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| `bm25_default` (`k1=1.5, b=0.75`) | 0.7467 | 0.7226 | 0.6670 | 0.6382 | 4.20 | 8.24 | 225.28 | No |
| `bm25_tuned(1.2,0.75)` | 0.7467 | 0.7226 | 0.6677 | 0.6382 | 4.05 | 8.13 | 231.48 | **Yes** |
| `dense_minilm` (`all-MiniLM-L6-v2`) | 0.7533 | 0.7379 | 0.6451 | 0.6047 | 5.44 | 5.48 | 183.69 | **Yes** |
| `hybrid_rrf_default` (`k=60, pool=20`) | **0.7867** | **0.7660** | 0.6976 | 0.6554 | 9.66 | 13.70 | 101.06 | No |
| **`hybrid_rrf_tuned`** (`k=10, pool=100, w_d=0.3, w_b=0.7`) | 0.7700 | 0.7511 | **0.7080** | **0.6795** | 9.55 | 13.63 | 101.97 | **Yes** |
| `hybrid_rerank_c20` (`ms-marco-MiniLM-L-6-v2`) | 0.7767 | 0.7518 | 0.6886 | 0.6528 | 210.00 | 282.61 | 4.50 | No |
| `hybrid_rerank_tun_c10` | 0.7667 | 0.7402 | 0.6843 | 0.6495 | 133.82 | 194.94 | 6.67 | No |

![BEIR SciFact Quality vs Latency Pareto Frontier](../benchmarks/eval_m3/pareto_scifact_test.svg)

### Negative Results & Failure Examples Preserved
- **Cross-encoder regression**: `ms-marco-MiniLM-L-6-v2` (`max_length=256`) **dropped** SciFact `nDCG@10` from `0.7080 → 0.6886` (`C=20`) while adding ~20× latency (`p95=282.6ms`). Concrete regressions: Q660 (`Ivermectin is used to treat onchocerciasis.`, `1.0 → 0.356`) and Q70 (`Activation of PPM1D suppresses p53 function.`, `1.0 → 0.382`).
- **Chunking trade-off (`dev`)**: BM25 peaked on full abstracts (`0.6679` vs `0.6267` at `c400_o80`); dense MiniLM (256-token limit) improved on `sub1k` from `0.7950` (full) → `0.8145` (`c600_o100`).
- **Synthetic diagnostic**: On `campus_synthetic/test`, paraphrase `nDCG@10` rose from `0.7000` (BM25) → `0.9262` (dense/rerank), confirming complementary lexical + semantic behavior.

## 3. Vector Index Scaling (Milestones 4 & 4b)

- **Realistic semantic workload** ([pgvector_semantic_report.json](../benchmarks/eval_m4_semantic/pgvector_semantic_report.json)):
  - `17,135` real `c600_o100` chunks (`300` real queries, `exact p95=1.83ms`):
    - **Recall@10 ≥ 0.90**: `hnsw_ef10` → **`0.9110`**, `p95=0.192ms`, `7,092 QPS` (`9.5×` faster).
    - **Recall@10 ≥ 0.95**: `hnsw_ef20` → **`0.9533`**, `p95=0.224ms`, `6,452 QPS` (`8.2×` faster).
  - `100K` manifold-scaled semantic (`sigma=0.004`, `cos≈0.997` to parent, `exact p95=10.05ms`, HNSW build `5.97s`, IVFFlat build `1.59s`):
    - **Recall@10 ≥ 0.90**: `hnsw_ef64` → **`0.9180`**, `p95=0.407ms`, `3,610 QPS` (`24.7×` faster).
    - **Recall@10 ≥ 0.95**: `hnsw_ef160` → **`0.9727`**, `p95=0.958ms`, `1,623 QPS` (`10.5×` faster).
  - All `EXPLAIN (ANALYZE, BUFFERS)` plans verified (`Seq Scan` for exact, named `Index Scan` for HNSW/IVFFlat).
- **Synthetic worst-case stress case preserved** ([pgvector_scaling_report.json](../benchmarks/eval_m4/pgvector_scaling_report.json)): uniform-on-`S^383` noise (`norm ≈ 4.9 >> center 1.0`) yielded low ANN recall (`hnsw_ef100=0.251`), `3.95ms/row` HNSW insert overhead (~51× exact), and planner fallback to B-Tree on `0.5%` cold-course filter (`0.128ms`, `R@10=1.0`).
- **Safety cap**: `1M` vectors not executed on 16 GB RAM (projected heap `1.57 GB`, HNSW `1.95 GB`).

![Semantic pgvector Recall@10 vs Latency p95](../benchmarks/eval_m4_semantic/pgvector_semantic_pareto.svg)

## 4. Durable Ingestion, Lifecycle & Reliability (Milestones 5–8)

- **Durable queue** ([durable_queue_report.json](../benchmarks/eval_m5/durable_queue_report.json), PostgreSQL `FOR UPDATE SKIP LOCKED`, no Redis/Kafka):
  - `2 workers × 2`: `169.73 jobs/s`, lag `p95=575ms`, **`0` duplicate chunks**.
  - `4 workers × 2`: `297.06 jobs/s`, lag `p95=321ms`, **`0` duplicate chunks**.
  - `SIGKILL` recovery (`lease=0.5s`): `~666.7ms`, `attempts=2`, `status=succeeded`.
- **Lifecycle & API integration** (`003_document_lifecycle.sql`, `004_queue_lifecycle_link.sql`): versioned blue-green replacement, delete-during-ingestion abort, cursor-checkpointed resumable backfill, atomic index switch & rollback verified end-to-end against isolated PostgreSQL 17.
- **Security & tenant isolation** (`005_rls_and_runtime_reliability.sql`):
  - Permanent `FORCE ROW LEVEL SECURITY` enforced by non-superuser `NOBYPASSRLS` role `campusai_app` (verified even on unfiltered `SELECT` and cross-tenant `INSERT`).
  - API auth returns `404` on cross-tenant retrieve/upload/replace/delete.
  - Prompt fences escape closing tags; fabricated `[Source N]` markers are stripped.
  - Simulated zero-API-cost eval ([answer_eval_simulated_report.json](../benchmarks/eval_m7/answer_eval_simulated_report.json)): `citation_validity=1.0`, `unanswerable_abstention=1.0 (5/5)`. **No paid LLM or human review run executed** (see [HUMAN_REVIEW_PROTOCOL.md](HUMAN_REVIEW_PROTOCOL.md)).
- **Open-loop health/root baseline (M8)** ([load_and_reliability_report.json](../benchmarks/eval_m8/load_and_reliability_report.json), `1 uvicorn + 2 workers + PG17`, `/health/ready` & `/`):
  - `sustained_25rps`: `25.21 RPS` goodput, `p95=11.53ms`, `0%` errors.
  - `overload_90rps`: `90.32 RPS` goodput, `p95=3.36ms`, `0%` errors (`L=λW ≈ 0.18 < max_in_flight=8`).
  - `SIGKILL worker-0`: `18/18` jobs succeeded, `fault.pdf` recovered in `1,983.5ms`, `post_fault_25rps` `p95=16.03ms`.

![Open-Loop Health/Root Baseline Goodput](../benchmarks/eval_m8/load_latency_timeline.svg)

- **Real authenticated hybrid-retrieval saturation & recovery (Task 8b)** ([retrieval_saturation_report.json](../benchmarks/eval_m8b/retrieval_saturation_report.json), local RS256 JWKS, `uvicorn` connected as `campusai_app_login` `NOBYPASSRLS`, `2,000` real SciFact chunks with HNSW + GIN FTS, `max_in_flight=4`, offline `all-MiniLM-L6-v2` + 2 OS worker processes):
  - **Real bugs caught & fixed under load**:
    1. Sync FastAPI dependency threadpools dropped `ContextVar` values (`tenant_user_id_var`), fixed by setting tenant context inside `require_course_owner` / document route entrypoints.
    2. Unserialized concurrent `SentenceTransformer.encode()` raised tail latency to `p95=360ms` and caused crashes under `140 RPS`; adding `_local_model_lock` in `embedding_service.py` dropped `10 RPS` `p95` from `360.2ms → 68.6ms` (`~5.2×`) with zero 5xx errors.
  - **Open-loop arrival-rate ramp**:
    - `steady_10rps`: `10.10 RPS` goodput, `p50=65.3ms`, `p95=68.6ms`, `0` 429s, `0` errors.
    - `ramp_40rps`: `39.11 RPS` goodput (`38.78` SLO ≤100ms), `p95=89.3ms`, `1` 429 (`0.8%`), `0` errors.
    - `overload_100rps`: `97.94` offered → `30.56 RPS` goodput (`27.42` SLO), **`172` clean `429` rejections (`68.8%`)**, `0` errors.
    - `recovery_10rps` (after `SIGKILL worker-0`): `10.08 RPS` goodput, `p95=71.9ms`, `0` 429s, `0` errors; `17/17` ingestion jobs succeeded.
  - **Reliability checks**: client socket cancellations left `in_flight=0`; cross-process PostgreSQL `course_cache_epochs` bump (`0 → 1`) purged `1` stale entry with `0` stale hits; `campusai_app_login` returned `404` on cross-tenant retrieve and `0` leaked chunks; post-DB-terminate probe returned `200` (`520ms`, `0` lingering idle backends to terminate).

![Authenticated Hybrid Retrieval Saturation](../benchmarks/eval_m8b/retrieval_saturation_goodput.svg)
![Hybrid Retrieval Latency Ramp](../benchmarks/eval_m8b/retrieval_latency_ramp.svg)

- **Post-merge pooled + per-user admission re-run** ([retrieval_saturation_report.json](../benchmarks/eval_m8b_pooled/retrieval_saturation_report.json)): preserving `origin/main`'s `ConnectionPool` (`db_pool_max_size=4`) + `ai_max_concurrent_per_user=1` alongside our transaction-local RLS reset kept **100% of served `200 OK` requests (148/148) below `74 ms`** across all phases (`steady_10rps p95=66.4ms`, `ramp_40rps p95=67.9ms` with `74` clean `429`s, `overload_100rps p95=70.8ms / p99=72.4ms` with `208` clean `429`s, `recovery_10rps p95=59.7ms`, `0` errors). Pre-merge unpooled baseline in `benchmarks/eval_m8b/` preserved verbatim for provenance.

## Known Technical Debt / Audit Notes
- Resolved in final backend audit: removed duplicate `"dependencies"` key in `backend/package.json` (preserving `ws`), removed `pytest` from `ai-service/requirements-production.txt`, redacted local absolute path from `benchmarks/baseline/environment.json`, added `evaluation` to CI `compileall`, and verified active `pg_terminate_backend` interruption + recovery.
- Legacy `lifecycle_enabled`, `ingestion_mode="queue"`, and `enforce_db_rls` default to opt-in for backward compatibility with unmigrated databases (see [MIGRATION_AND_ROLLOUT.md](MIGRATION_AND_ROLLOUT.md)).
- `ai-service/requirements.txt` retains `pytest` for CI.
- Single-machine benchmarks do not substitute for multi-node production load testing.
