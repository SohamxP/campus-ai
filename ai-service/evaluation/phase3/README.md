# CampusAI retrieval benchmark

This evaluation calls the same PostgreSQL vector search, PostgreSQL full-text search, reciprocal rank fusion and cross-encoder reranking functions used by CampusAI. It does not generate answers or train models.

## Why this exists

The historical 42-question course-specific evaluation is retained in evaluation/results.txt. It used filename/page labels and reported whether any expected source appeared in the first K hits (Hit@K). It requires the original indexed course and may incur embedding API calls. This new benchmark instead uses original, versioned academic passages with explicit chunk IDs, multiple relevant chunks where needed, two courses, and distractors. It has 48 passages and 24 questions. No student data or production database is involved.

## Reproduce

From the repository root, start a disposable local PostgreSQL instance:

```bash
docker run --rm -d --name campusai-eval -p 127.0.0.1:55432:5432 \
  -e POSTGRES_DB=campusai_eval -e POSTGRES_USER=campusai_eval \
  -e POSTGRES_PASSWORD=campusai_eval pgvector/pgvector:0.8.1-pg16
cd ai-service
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m evaluation.phase3.run --repeats 2 --report benchmark-report.json
docker stop campusai-eval
```

Run after the container is ready. First execution downloads the public MiniLM embedding and MS MARCO cross-encoder models; subsequent runs can use the Hugging Face cache. The benchmark explicitly ignores your production DSN, API keys and embedding provider. It uses only the fixed loopback DSN, a checked database identity, and session-local temporary tables. Never point it at a real course database. No paid API or new hosted service is needed. CI executes the same command and publishes the JSON artifact under **campusai-retrieval-benchmark**.

## Protocol

- Four methods: vector (cosine distance), keyword (PostgreSQL websearch/ts_rank_cd), hybrid (RRF), hybrid + cross-encoder.
- Local all-MiniLM-L6-v2, 384-dimensional embeddings; same retrieval and reranking code as production, with resolved model revisions recorded.
- Top five results per method; actual production candidate limits are retained.
- Binary chunk-level labels. Recall@K = distinct relevant results in first K / number of labeled relevant chunks. Hit@K = at least one relevant result found. Precision@K uses denominator K, even when fewer than K results are returned. MRR@K = reciprocal rank of first relevant result or zero. nDCG@K = discounted binary gain divided by ideal discounted gain.
- Metrics are macro-averaged over questions from the first measured repeat. Later repeats measure latency and flag ranking differences. Results are checked for cross-course leakage and duplicate chunk IDs.
- Warm CPU latency uses two repeats, one warm-up per method, rotated evaluation order, p50 median and nearest-rank p95. Retrieval timing excludes model loading and DB connection establishment. The with-embedding timing adds measured local query embedding latency for vector-based methods; keyword needs no embedding. No LLM response time is measured.
- JSON includes corpus checksum, git commit, model revisions, runtime versions, per-query returned IDs, metrics, repeat timings and aggregate metrics.

## Interpret correctly

This is a small hand-authored synthetic benchmark, not a production load test or an independent academic dataset. It is useful for comparing behavior, catching cross-course leaks, and establishing a repeatable baseline; it does not prove that local embeddings outperform production OpenAI embeddings or that reranking always helps. There are no scanned PDFs, long documents, unanswerable queries, generation-faithfulness judgments, ANN-index measurements or production-network timings. Model revisions are recorded, not locked across future runs; compare reports only if model revision, corpus checksum and relevant configuration match. Numerical thresholds should be established from actual baseline results, not fabricated. CI verifies successful execution and isolation; no unjustified minimum accuracy target is enforced yet.

Future work: add held-out real-world public material, document ingestion/chunking evaluation, answer citation and faithfulness checks, model revision pinning for controlled A/B experiments, and scale tests before tuning retrieval.

See [Phase 4A experiments and regression gates](PHASE4.md) for the same-run legacy comparisons and candidate-budget experiment.
