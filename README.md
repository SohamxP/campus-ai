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
Next.js / React web app
    -> Node.js / Express application API
    -> Python / FastAPI study service
        -> PostgreSQL / pgvector (documents, embeddings, study data)
        -> Embedding model and cross-encoder reranker
        -> Gemini generation
```

Supabase provides authentication and PostgreSQL. The Expo mobile client is experimental.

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
| Web | Next.js, React, TypeScript |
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

The December 2 reference CI run passed 86 backend tests, isolated database checks, retrieval and reliability gates, and frontend checks. See [release verification](docs/release-verification.md) for exact scope and commit.

## Technical Notes

- [Study recommendations and review scheduling](ai-service/evaluation/ADAPTIVE_LEARNING.md)
- [Conversations and streaming](ai-service/evaluation/CONVERSATION.md)
- [Reliability and evaluation](ai-service/evaluation/RELIABILITY.md)
- [Authentication setup](docs/authentication.md)

## Limitations

AI responses may be incorrect and should be verified against course materials. Benchmark results use small authored datasets; simulated load tests do not establish production capacity. In-process ingestion and admission limits are not distributed infrastructure. Durable ingestion, distributed rate limiting, real-model answer evaluation and sustained production load testing remain future work.
