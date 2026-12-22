# Reproducibility Guide

Commands to reproduce every test suite and benchmark artifact locally on macOS/Linux without touching production Supabase or paid APIs.

## 1. Environment & Offline CI-Safe Tests

```sh
cd ai-service
HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 \
  SUPABASE_URL=https://example.supabase.co \
  SUPABASE_ANON_KEY=test-anon-key \
  DATABASE_URL=postgresql://user:password@localhost:5432/testdb \
  OPENAI_API_KEY=test-openai-key \
  OPENAI_MODEL=gpt-5.6-luna \
  FRONTEND_URL=http://localhost:3000 \
  .venv/bin/pytest -v --ignore=tests/test_database.py
```

## 2. Datasets & Retrieval Benchmarks (M1–M3)

```sh
# Rebuild CC0 synthetic suite + download/verify BEIR SciFact (SHA-256 checked)
ai-service/.venv/bin/python ai-service/evaluation/build_synthetic_dataset.py
ai-service/.venv/bin/python ai-service/evaluation/prepare_beir_scifact.py --download

# BM25 baseline (M2)
cd ai-service && .venv/bin/python -m evaluation.run_benchmark --dataset-dir ../benchmarks/datasets/beir_scifact --split test --output-json ../benchmarks/eval_m2/bm25_scifact_test.json

# Full M3 sweep (dev tuning -> held-out test, offline cached MiniLM models)
cd ai-service && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -m evaluation.optimize_retrieval --out-dir ../benchmarks/eval_m3

# Simulated answer / citation / abstention eval (M7, zero paid LLM calls)
cd ai-service && .venv/bin/python -m evaluation.answer_eval --out-json ../benchmarks/eval_m7/answer_eval_simulated_report.json
```

## 3. Isolated Local PostgreSQL 17 + pgvector 1.0.0 Tests & Benchmarks (M4–M8)

```sh
# Start an isolated temporary cluster (never uses default port 5432)
/opt/homebrew/opt/postgresql@17/bin/initdb -D /tmp/campusai_pg_local -U postgres --auth=trust --encoding=UTF8 --locale=C
printf "\nlisten_addresses = '127.0.0.1'\nport = 55432\nunix_socket_directories = '/tmp/campusai_pg_local'\nshared_buffers = '1GB'\nmaintenance_work_mem = '1GB'\nmax_connections = 60\n" >> /tmp/campusai_pg_local/postgresql.conf
/opt/homebrew/opt/postgresql@17/bin/pg_ctl -D /tmp/campusai_pg_local -l /tmp/campusai_pg_local/pg.log start
/opt/homebrew/opt/postgresql@17/bin/psql -h 127.0.0.1 -p 55432 -U postgres -c "CREATE DATABASE campusai_local;"

# Run all live PostgreSQL integration tests (M4–M8)
cd ai-service && CAMPUSAI_LOCAL_TEST_DB_URL="postgresql://postgres@127.0.0.1:55432/campusai_local" \
  SUPABASE_URL=https://example.supabase.co SUPABASE_ANON_KEY=test-anon-key \
  DATABASE_URL=postgresql://user:password@localhost:5432/testdb OPENAI_API_KEY=test-openai-key \
  OPENAI_MODEL=gpt-5.6-luna FRONTEND_URL=http://localhost:3000 \
  .venv/bin/pytest -v tests/test_pgvector_schema.py tests/test_durable_queue.py tests/test_lifecycle.py tests/test_e2e_lifecycle_api.py tests/test_security_and_isolation.py tests/test_reliability_and_rls.py

# Run pgvector scaling (M4 stress + M4b semantic), queue (M5), and load/fault (M8) benchmarks
cd ai-service && .venv/bin/python -m evaluation.benchmark_pgvector --dsn "postgresql://postgres@127.0.0.1:55432/campusai_local" --out-dir ../benchmarks/eval_m4
cd ai-service && .venv/bin/python -m evaluation.benchmark_pgvector_semantic --dsn "postgresql://postgres@127.0.0.1:55432/campusai_local" --out-dir ../benchmarks/eval_m4_semantic
cd ai-service && .venv/bin/python -m evaluation.benchmark_queue --dsn "postgresql://postgres@127.0.0.1:55432/campusai_local" --out-json ../benchmarks/eval_m5/durable_queue_report.json
cd ai-service && .venv/bin/python -m evaluation.benchmark_load --dsn "postgresql://postgres@127.0.0.1:55432/campusai_local" --out-dir ../benchmarks/eval_m8

# Run Task 8b authenticated hybrid retrieval saturation benchmark (real RS256 JWKS + campusai_app_login RLS + MiniLM)
cd ai-service && HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 .venv/bin/python -m evaluation.benchmark_retrieval_saturation --admin-dsn "postgresql://postgres@127.0.0.1:55432/campusai_local" --app-dsn "postgresql://campusai_app_login:benchpass@127.0.0.1:55432/campusai_local" --out-dir ../benchmarks/eval_m8b

# Clean up temporary cluster
/opt/homebrew/opt/postgresql@17/bin/pg_ctl -D /tmp/campusai_pg_local stop -m fast && rm -rf /tmp/campusai_pg_local
```
