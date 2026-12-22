# CampusAI

CampusAI is a study workspace for organizing course materials and asking questions grounded in uploaded PDFs. It also generates quizzes and flashcards and tracks study progress.

[Live demo](https://campusai.sohampanchal.dev)

## Features

- Create courses, upload documents and track ingestion status.
- Ask questions with retrieved course excerpts and source references.
- Continue conversations, optionally save chats and stop streamed responses.
- Generate quizzes and flashcards, track mastery and review due cards.
- Use adaptive study recommendations based on previous attempts.

## Architecture

```text
Web app (React / Next.js in apps/web; parallel Vue 3 / Frappe UI candidate in apps/web-vue)
    -> Node.js / Express application API
    -> Python / FastAPI study service
        -> PostgreSQL / pgvector (documents, embeddings, study data)
        -> Embedding model and cross-encoder reranker
        -> Gemini generation
```

`apps/web` remains preserved until preview deployment and live parity checks complete for `apps/web-vue`. Supabase provides authentication and PostgreSQL. The Expo mobile client is experimental.

## Retrieval Pipeline

PDF text is extracted, split into page-aware chunks and embedded asynchronously. Course-scoped vector search and keyword search retrieve candidates. Reciprocal rank fusion combines the rankings and a cross-encoder reranks the shortlist. Relevant excerpts are passed to the generation model with source metadata.

The service uses bounded concurrency, a query embedding cache, database connection pooling and fallback to hybrid retrieval when the reranker fails. It supports cancellable SSE streaming. Citation numbers are checked against retrieved sources, but that does not establish factual accuracy.

## Evaluation

A controlled benchmark uses 24 labeled queries and 48 synthetic document chunks in an isolated PostgreSQL/pgvector database.

| Reranker candidate budget | Recall@5 | Warm median latency |
| --- | ---: | ---: |
| 20 | 100% | 99.2 ms |
| 10 | 100% | 56.4 ms |

Reducing the candidate budget lowered median retrieval latency by 43.1% in this run. These timings exclude model loading, generation and new connection creation, and are not production measurements.

A historical course-specific evaluation reported 97.62% Hit@5 across 42 questions. Hit@5 measures whether at least one relevant result appears in the top five; it is not the same as Recall@5.

- [Verified results and limitations](docs/release-verification.md)
- [Reproduce retrieval benchmark](ai-service/evaluation/phase3/README.md)
- [Historical results](ai-service/evaluation/results.txt)

## Tech Stack

| Layer | Technologies |
| --- | --- |
| Web | Next.js / React (`apps/web`) & parallel Vue 3 / Frappe UI (`apps/web-vue`), TypeScript |
| App API | Node.js, Express |
| Study service | Python, FastAPI |
| Database | PostgreSQL, pgvector, Supabase |
| AI | Gemini generation, local or OpenAI embeddings, hybrid retrieval, cross-encoder reranking |

## Running Locally

Use Node.js, npm, Python and a development PostgreSQL/Supabase project with pgvector. Configure the supplied environment examples with your own development credentials. Keep secrets server-side.

### Application backend

```bash
cd backend
npm install
cp .env.example .env
npm run dev
```

Configure the JWT secret, Supabase URL and service role key in `.env` before starting. Default port: 5001.

### AI service

```bash
cd ai-service
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install sentence-transformers
cp .env.example .env
```

On Windows, activate with `.venv\Scripts\activate`. Configure `DATABASE_URL`, Supabase settings and the selected embedding provider/model/dimensions before starting.

For generation, follow [Gemini configuration](docs/gemini-migration.md). Preserve existing embedding configuration when using an already indexed database. Follow the deployment migration process for [flashcard review](ai-service/sql/flashcard_review_state.sql) and [saved conversations](ai-service/sql/saved_conversations.sql); do not run destructive setup on existing data.

```bash
uvicorn app.main:app --reload
```

API documentation: http://localhost:8000/docs.

### Web app

```bash
cd apps/web
npm install
npm run dev
```

Open http://localhost:3000. See [web setup](apps/web/README.md).

### Vue 3 / Frappe UI web app (`apps/web-vue`)

```bash
cd apps/web-vue
npm ci
cp .env.example .env.local
npm run dev
```

Open http://localhost:5173. See [migration audit, deployment & rollback](docs/FRONTEND_MIGRATION_AUDIT.md) for Vercel settings, env var mapping (`NEXT_PUBLIC_*` → `VITE_*`) and Supabase auth callback setup.

## Frappe UI Migration Preview

Parallel Vue 3 / Frappe UI candidate (`apps/web-vue`) with native Frappe UI components, light/dark themes, zero npm audit advisories, deferred history fetching and split Engineering Lab bundles. Full parity matrix, security audit, and controlled React-vs-Vue measurements: [FRONTEND_MIGRATION_AUDIT.md](docs/FRONTEND_MIGRATION_AUDIT.md). All screenshots below use synthetic data.

| Landing (Light) | Landing (Dark) |
| --- | --- |
| ![Frappe UI landing light](docs/screenshots/frappe-ui/welcome-desktop-light.png) | ![Frappe UI landing dark](docs/screenshots/frappe-ui/welcome-desktop-dark.png) |

| Dashboard (Light) | Dashboard (Dark) |
| --- | --- |
| ![Frappe UI dashboard light](docs/screenshots/frappe-ui/dashboard-desktop-light.png) | ![Frappe UI dashboard dark](docs/screenshots/frappe-ui/dashboard-desktop-dark.png) |

| Citation Inspector | Study Workspace (Dark) |
| --- | --- |
| ![Frappe UI citation modal](docs/screenshots/frappe-ui/study-citation-light.png) | ![Frappe UI study workspace dark](docs/screenshots/frappe-ui/study-desktop-dark.png) |

| Learning Progress | Vector Search Lab (Dark) | Dashboard (Mobile) |
| --- | --- | --- |
| ![Frappe UI progress](docs/screenshots/frappe-ui/progress-desktop-light.png) | ![Frappe UI vectors lab dark](docs/screenshots/frappe-ui/lab-vectors-dark.png) | ![Frappe UI dashboard mobile](docs/screenshots/frappe-ui/dashboard-mobile-light.png) |

## Testing

```bash
cd ai-service
pytest
```

```bash
cd apps/web
npm test
npm run build
```

```bash
cd apps/web-vue
npm run lint
npm run typecheck
npm test
npm run build
```

The December 2 reference CI run passed 86 backend tests, isolated database checks, retrieval and reliability gates, and frontend checks. See [release verification](docs/release-verification.md) and [frontend migration audit](docs/FRONTEND_MIGRATION_AUDIT.md) for exact scope and commit.

## Technical Notes

- [Study recommendations and review scheduling](ai-service/evaluation/ADAPTIVE_LEARNING.md)
- [Conversations and streaming](ai-service/evaluation/CONVERSATION.md)
- [Reliability and evaluation](ai-service/evaluation/RELIABILITY.md)
- [Authentication setup](docs/authentication.md)

## Engineering Lab

Public, zero-credential interactive showcase of CampusAI's retrieval, vector search, durable ingestion, reliability and architecture — backed verbatim by committed local benchmark artifacts:

- **Landing page** (`/engineering-lab`): headline metrics and navigation across all five labs.
- **Architecture & case study** (`/engineering-lab/architecture`): interactive component explorer, 4 end-to-end flows, negative results and `core_config.py` rollout matrix.
- **Retrieval & ranking** (`/engineering-lab/retrieval`): offline replay across 5 methods on 36 synthetic passages plus held-out SciFact leaderboard.
- **Vector search** (`/engineering-lab/vectors`): exact scan, IVFFlat and HNSW recall-latency Pareto explorer, course-scoped filtering, write overhead and 1M projection.
- **Durable ingestion** (`/engineering-lab/ingestion`): recorded `eval_m5` queue throughput and SIGKILL recovery plus deterministic lifecycle simulations.
- **Reliability & security** (`/engineering-lab/reliability`): authenticated hybrid-retrieval saturation, SLO goodput, non-controlled policy contrast, pooling, cache epochs and RLS isolation.

| Engineering Lab | Vector Search (Dark) |
| --- | --- |
| ![Engineering Lab desktop](docs/screenshots/engineering-lab-desktop.png) | ![Vector search lab dark mode](docs/screenshots/vectors-lab-dark.png) |

| Reliability & Saturation | Architecture Explorer |
| --- | --- |
| ![Reliability lab desktop](docs/screenshots/reliability-lab-desktop.png) | ![Architecture explorer desktop](docs/screenshots/architecture-lab-desktop.png) |

## Engineering & Retrieval Benchmarks

All retrieval, vector scaling, durable queue, lifecycle, isolation, and load
benchmarks below were measured on a single Apple M4 MacBook Air (16 GB RAM,
local PostgreSQL 17.10 + `pgvector 1.0.0`, offline cached MiniLM models, `$0` API
spend). See the full [Engineering Case Study](docs/ENGINEERING_CASE_STUDY.md),
[Dataset Card](benchmarks/datasets/DATASET_CARD.md),
[Migration & Rollout Guide](docs/MIGRATION_AND_ROLLOUT.md), and
[Reproducibility Guide](docs/REPRODUCIBILITY.md).

| Area | Key Measured Result | Artifact |
| --- | --- | --- |
| Retrieval (`beir_scifact/test`, `n=300`) | Tuned hybrid RRF: **`nDCG@10 = 0.7080`**, `MRR@10 = 0.6795`, `p95 = 13.63ms` (beat BM25 `0.6677`, dense `0.6451`, and MS MARCO reranker `0.6886` @ `282.6ms`) | [report](benchmarks/eval_m3/retrieval_optimization_report.json) |
| Semantic `pgvector` (`17K` real chunks) | `hnsw_ef20`: **`Recall@10 = 0.9533`**, `p95 = 0.224ms`, `6,452 QPS` (`8.2×` vs exact) | [report](benchmarks/eval_m4_semantic/pgvector_semantic_report.json) |
| Semantic `pgvector` (`100K` scaled) | `hnsw_ef160`: **`Recall@10 = 0.9727`**, `p95 = 0.958ms`, `1,623 QPS` (`10.5×` vs exact) | [plot](benchmarks/eval_m4_semantic/pgvector_semantic_pareto.svg) |
| Durable PG queue (`SKIP LOCKED`) | `4 workers × 2`: **`297.06 jobs/s`**, `0` duplicate chunks; `SIGKILL` recovery `~667ms` | [report](benchmarks/eval_m5/durable_queue_report.json) |
| Open-loop health/root baseline (M8) | `/health/ready` & `/`: `25 RPS` (`p95=11.5ms`), `90 RPS` (`p95=3.4ms`), `0%` error; `18/18` jobs survived `SIGKILL` | [report](benchmarks/eval_m8/load_and_reliability_report.json) |
| Authenticated hybrid saturation (Task 8b) | `POST /query/retrieve-hybrid` (`RS256` + `campusai_app_login` RLS + MiniLM + HNSW): `40 RPS` (`p95=89.3ms`, `0.8%` 429); `100 RPS` (`68.8%` clean `429`, `0` 5xx); `10 RPS` recovery (`p95=71.9ms`) | [report](benchmarks/eval_m8b/retrieval_saturation_report.json) |
| Tenant isolation & prompt security | Permanent `FORCE RLS` (`campusai_app`, `NOBYPASSRLS`), `404` API auth checks, prompt-fence escaping, invalid citation stripping | [tests](ai-service/tests/test_security_and_isolation.py) |

## Limitations

AI responses may be incorrect and should be verified against course materials. Benchmark results are single-machine local measurements (`1M` vector scale capped at `100K` on 16 GB RAM) and do not establish multi-node production capacity. Automated answer/citation checks use deterministic extractive or mocked generation rather than paid LLM or independent human evaluation. Durable queue, lifecycle versioning, and DB-layer RLS enforcement default to opt-in feature flags for backward compatibility with unmigrated databases (see [migration guide](docs/MIGRATION_AND_ROLLOUT.md)).
