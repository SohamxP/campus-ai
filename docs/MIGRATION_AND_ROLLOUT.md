# Migration, Activation & Rollback Guide

Safe rollout order for upgrading an existing CampusAI PostgreSQL database to the
versioned, durable-queue, RLS-enforced retrieval stack. All new capabilities
default to **off** for full backward compatibility with legacy deployments.

## 1. Migration Order (Apply Sequentially)

Run each SQL file against your PostgreSQL 17 + `pgvector >= 0.8` database (tested with `pgvector 1.0.0`):

1. `ai-service/sql/001_ai_schema.sql` — base `courses` (incl. `code`), `documents`, `document_chunks` (`vector(384)` + stored `content_tsv` GIN index).
2. `ai-service/sql/002_ingestion_queue.sql` — `ingestion_jobs` queue (`SKIP LOCKED` + partial indexes) and `content_sha256`.
3. `ai-service/sql/003_document_lifecycle.sql` — `index_versions`, `document_versions`, `active_version_id`, `deleted_at`, blue-green partial unique indexes.
4. `ai-service/sql/004_queue_lifecycle_link.sql` — links `ingestion_jobs` to `document_version_id` and `index_version_id`.
5. `ai-service/sql/005_rls_and_runtime_reliability.sql` — non-superuser `campusai_app` (`NOBYPASSRLS`) role, permanent `FORCE ROW LEVEL SECURITY` policies, and `rate_limit_buckets`.
6. `ai-service/sql/006_cache_epochs.sql` — `course_cache_epochs` shared invalidation table with RLS.

## 2. Feature Flags & Safe Defaults

| Env Var | Default | Purpose |
| --- | --- | --- |
| `INGESTION_MODE` | `in_process` | Set to `queue` to enqueue uploads durably into `ingestion_jobs`. |
| `LIFECYCLE_ENABLED` | `false` | Set to `true` to enable versioned uploads, `/replace`, tombstones, and active-index visibility filtering. |
| `ENFORCE_DB_RLS` | `false` | Set to `true` when `DATABASE_URL` connects as a `NOBYPASSRLS` role inheriting `campusai_app` (`set_config('app.current_user_id', ...)` per transaction). |
| `MAX_IN_FLIGHT_REQUESTS` | `32` | Bounded in-flight concurrency gate (returns HTTP `429` + `Retry-After: 5` when saturated; see `ai-service/app/main.py` and `app/services/admission.py`). |
| `ENABLE_RERANKER` | `true` | Cross-encoder toggle; set `false` for lower latency (see `benchmarks/eval_m3/` negative result on SciFact). |

## 3. Activation Steps

1. Create a login role inheriting `campusai_app` (never a superuser):
   ```sql
   CREATE ROLE campusai_app_login LOGIN PASSWORD '<strong-secret>'
     IN ROLE campusai_app NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
   ```
2. Register and activate an initial `index_versions` row (`register_index_version(..., activate=True)`).
3. Start one or more independent worker processes:
   ```sh
   python -m app.worker.runner --dsn "$WORKER_DATABASE_URL" --concurrency 2 --lease-seconds 30
   ```
4. Flip `INGESTION_MODE=queue`, `LIFECYCLE_ENABLED=true`, and (after verifying `DATABASE_URL` uses `campusai_app_login`) `ENFORCE_DB_RLS=true`.
5. Restrict `/metrics` at the reverse proxy / private network if deploying publicly (it exposes only aggregate counters, latency histograms, and SLO booleans — zero PII, prompts, or document content).

## 4. Rollback Procedures

- **Immediate API fallback**: Set `LIFECYCLE_ENABLED=false`, `INGESTION_MODE=in_process`, `ENFORCE_DB_RLS=false` and restart API workers. Schema migrations `001`–`006` are additive/backward-compatible with legacy queries.
- **Embedding/index rollback**: Call `rollback_active_index_version(conn, previous_index_id)` to atomically switch retrieval back to a previously retired ready index version.
- **Queue drain**: Send `SIGTERM` to workers; in-flight jobs drain gracefully while preserving lease fencing. Expired leases remain safely claimable by restarted workers.

## 5. Remaining Known Limitations

- Single-machine local benchmarks only (Apple M4, 16 GB RAM, passive cooling); no multi-node or production internet load testing performed.
- `1M` vector scale capped at `100K` on 16 GB unified memory.
- Automated answer/citation checks use deterministic extractive/mocked generation (`$0.00` spend), not paid LLM or independent human review.
- `ENFORCE_DB_RLS=true` works with `psycopg_pool.ConnectionPool` (`DB_POOL_ENABLED=true`, default `max_size=4`), applying transaction-local `set_config('app.current_user_id', ..., true)` on checkout and clearing the session GUC on return (see `ai-service/app/db/database.py`).
- `ai-service/requirements.txt` retains `pytest` for CI; `requirements-production.txt` has `pytest` removed.
- `.github/workflows/ci.yml` runs CI-safe tests excluding DB tests (no PG service container configured in CI yet).
