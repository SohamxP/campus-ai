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
| 4 | Vector database scaling | Next | Pending (exact vs HNSW vs IVFFlat in PostgreSQL/pgvector; **blocker: local pgvector extension not yet installed**) |
| 5 | Durable ingestion and distributed workers | Pending | Pending |
| 6 | Document and index lifecycle | Pending | Pending |
| 7 | Answer quality and tenant isolation | Pending | Pending |
| 8 | Distributed reliability and load testing | Pending | Pending |
| 9 | Public engineering evidence | Pending | Pending |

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
- **No local pgvector extension yet**: Homebrew `postgresql@17` is installed, but `vector*` extension files are absent; Docker daemon is not accessible from the sandbox environment. Needed before Milestone 4 (pgvector scaling) and Milestone 5–6 (real PG integration tests).
- **Missing AI schema DDL**: Repository lacks SQL migrations for `courses`, `documents`, and `document_chunks`. Local schema DDL will be authored for isolated testing in Milestones 4–6.

## Exact Next Task
**Milestone 4 — Vector database scaling**:
1. Resolve local `pgvector` availability (install `pgvector` for Homebrew `postgresql@17` or enable Docker with `pgvector/pgvector:pg17`).
2. Provision isolated local PostgreSQL database with `vector` extension and CampusAI chunk schema DDL (never touch `.env` or prod Supabase).
3. Benchmark exact scan vs HNSW vs IVFFlat across 10K, 100K, and 1M (where safe within 16 GB RAM) synthetic vectors: recall@k vs exact, build time, disk size, memory, latency p50/p95/p99, QPS, tenant/course filters, update/delete overhead, and `EXPLAIN ANALYZE` plans.
