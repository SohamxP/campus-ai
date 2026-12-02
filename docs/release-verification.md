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

## Production release checklist

Use the CampusAI backend service in Render, not any other service. Verify the selected branch is main and the deployed commit includes PR #21. Existing production document vectors must retain their original embedding provider, model and dimensions. Do not increase quotas, switch models, enable paid billing or change secrets to complete these checks.

1. Verify the existing Supabase migration metadata for `flashcard_review_state` and `saved_conversations`: RLS enabled, no anon/authenticated direct access, correct cascading foreign keys. If absent, apply the corresponding reviewed additive SQL migration through the existing deployment process; do not rerun destructive setup scripts.
2. Deploy the current main revision on the CampusAI Render service. Check build/startup logs for dependency and model-load failures. Keep the existing service settings.
3. Check the backend liveness and readiness endpoints. Both should return HTTP 200. Readiness verifies database connectivity only.
   ```bash
   curl -i https://campus-ai-26gf.onrender.com/health
   curl -i https://campus-ai-26gf.onrender.com/health/ready
   ```
4. Open https://campusai.sohampanchal.dev and confirm the frontend is deployed from a compatible main revision.
5. Sign in using a dedicated test account and a non-sensitive synthetic course PDF. Verify course creation, ingestion, ready status, one grounded question and one follow-up, cited pages, flashcard/quiz generation, first-attempt mastery and adaptive recommendations, due-card rating and saved conversation reload/deletion. Reuse previously created test study materials where possible. Do not repeatedly generate content after quota exhaustion. Review the Gemini free-tier disclosure before sending content.
6. Confirm anonymous access and cross-course access are denied using controlled test accounts; verify the structured request logs without copying private content or tokens. Clean up only the disposable test records you created, with the test account owner's permission.
7. Record deployed revisions, smoke-test results, observed request IDs and any failures. Keep production measurements separate from the CI benchmark. If a deployment regresses, restore a previously verified compatible revision; additive tables may remain in place.

## Remaining work

No authenticated production smoke test or production load test has been recorded here. Durable ingestion jobs, a distributed rate limiter, live answer quality/entailment assessment and measured sustained load are not complete. Model answers should still be checked against course sources.

See [reliability design](../ai-service/evaluation/RELIABILITY.md), [retrieval benchmark](../ai-service/evaluation/phase3/README.md), [adaptive learning](../ai-service/evaluation/ADAPTIVE_LEARNING.md) and [conversations](../ai-service/evaluation/CONVERSATION.md).
