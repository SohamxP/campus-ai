# Release evidence and production verification

## Verified reference run: December 2, 2026

[GitHub Actions run 46837075522](https://github.com/SohamxP/campus-ai/actions/runs/46837075522), reviewed commit `3aa4a5fe44283dad01df27a43b320f762af73c60`, [PR #21](https://github.com/SohamxP/campus-ai/pull/21), merged commit `2a95c2387f6c08bb61b4b5422b032533d1e48b17`.

86 CI-safe backend tests passed (one warning); the frontend test/build, isolated PostgreSQL integrations, retrieval gates, and reliability gates passed. Both benchmark artifacts were uploaded (30-day retention). These results are for the tested source, not evidence that the production backend is running that commit.

### Retrieval: real PostgreSQL/pgvector, local neural models

24 labeled queries, 48 eligible synthetic chunks, two courses. Same-run comparison:

| Method | Recall@1 | Recall@5 | MRR@5 | nDCG@5 | Warm p50 (ms) | Warm p95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Vector | .771 | .958 | .910 | .919 | 9.4 | 10.0 |
| Relaxed keyword | .729 | 1.000 | .903 | .919 | 1.3 | 1.7 |
| Weighted hybrid | .771 | .958 | .917 | .924 | 10.9 | 11.8 |
| Legacy 20-candidate reranking | .771 | 1.000 | .927 | .937 | 99.2 | 107.7 |
| Compact 10-candidate reranking | .812 | 1.000 | .948 | .952 | 56.4 | 63.0 |

The compact configuration reduced warm median latency by 43.1% compared with legacy reranking in this run while preserving Recall@5. Timings include local query embedding where needed, exclude model loading, generation and new connection creation. The separate six-query contextual retrieval fixture improved Recall@5 from 5/6 to 6/6 (83.3% to 100%). The local SELECT 1 connection probe measured median 0.396 ms pooled versus 4.380 ms direct. Small authored corpora and local timings are not production results.

### Concurrency and failure injection

Actual application ASGI routes with mocked authentication, embedding and retrieval; simulated 100 ms Gemini HTTP response. Three bursts per user count; fixture quota resets isolate admission from production quotas.

| Concurrent users | Requests | Successful | HTTP 429 | Unexpected | Success p50 (ms) | Success p95/p99 (ms) | Success/sec | Rejection p95 (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 3 | 3 | 0 | 0 | 102.04 | 112.89 | 9.46 | — |
| 4 | 12 | 12 | 0 | 0 | 103.36 | 105.45 | 38.15 | — |
| 10 | 30 | 12 | 18 | 0 | 104.48 | 107.67 | 37.05 | 8.19 |
| 25 | 75 | 12 | 63 | 0 | 112.59 | 114.21 | 34.39 | 16.76 |
| 50 | 150 | 12 | 138 | 0 | 127.24 | 128.77 | 30.72 | 31.84 |

270 requests, 51 successes, 219 controlled rejections, zero unexpected statuses; peak provider concurrency four. No provider calls on rejected requests. The separate same-user burst also passed the per-user limit gate. All five failure cases passed: database outage, provider network error, quota/cooldown, malformed output and absent material. This demonstrates bounded admission and recovery, **not** support for 50 simultaneous live students. Actual inference latency, database contention, network overhead, sustained arrival rates and resource utilization are not represented. The answer rubric passed its authored positive/negative controls, not an evaluation of Gemini's real answers.

## Deployment checks

- Preserve the existing embedding provider, model and dimensions. Verify the additive review-state and saved-conversation migrations using the deployment's migration process.
- Confirm the deployed main revision, check liveness (`/health`) and database readiness (`/health/ready`).
- With a dedicated test account and synthetic PDF, verify ingestion, grounded questions, follow-ups, source references, quiz/flashcard review and saved conversations. Check anonymous and cross-course access denial.
- Record deployed revisions, observed errors and test results separately from CI. Use existing quota and billing settings; do not switch providers or enable paid billing for smoke tests.

No authenticated production smoke test or production load test is recorded here. Durable ingestion, distributed admission, actual model answer-quality assessment and sustained load measurement remain future work.

[Retrieval protocol](../ai-service/evaluation/phase3/README.md) · [Reliability](../ai-service/evaluation/RELIABILITY.md) · [Adaptive study](../ai-service/evaluation/ADAPTIVE_LEARNING.md) · [Conversations](../ai-service/evaluation/CONVERSATION.md)
