"""Run production retrieval functions against a disposable local PostgreSQL fixture.

No production DSN, secret, private document or paid provider is used.
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import subprocess
from time import perf_counter
from unittest.mock import patch
from uuid import NAMESPACE_URL, uuid5

from evaluation.phase3.dataset import load_corpus
from evaluation.phase3.metrics import score_ranking, summarize

DSN = "postgresql://campusai_eval:campusai_eval@127.0.0.1:55432/campusai_eval"
METHODS = ("vector", "keyword_strict", "keyword", "hybrid_legacy", "hybrid",
           "reranked_legacy", "hybrid_reranked", "reranked_10")
KS = (1, 3, 5)
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def fixture_uuid(value):
    return str(uuid5(NAMESPACE_URL, "campusai-phase3/" + value))


def source_revision(model_id):
    # Hugging Face cache paths include the resolved immutable revision.
    from huggingface_hub import hf_hub_download
    path = Path(hf_hub_download(model_id, "config.json"))
    return path.parent.name


def run(repeats: int):
    if repeats < 1 or repeats > 5:
        raise ValueError("repeats must be between 1 and 5")
    data, checksum = load_corpus()
    # Explicitly ignore all deployment credentials/configuration, even a local .env.
    os.environ.update(
        SUPABASE_URL="https://example.invalid", SUPABASE_ANON_KEY="benchmark-only",
        DATABASE_URL=DSN, EMBEDDING_PROVIDER="local", EMBEDDING_DIMENSIONS="384",
        OPENAI_API_KEY="", GEMINI_API_KEY="", GEMINI_FREE_TIER_CONFIRMED="false",
        HF_HUB_DISABLE_IMPLICIT_TOKEN="1", TOKENIZERS_PARALLELISM="false",
    )
    import numpy as np
    import psycopg
    import torch
    from pgvector.psycopg import register_vector
    from app.core_config import settings
    from app.db import retrieval_repository as repository
    from app.services import embedding_service

    torch.set_num_threads(2)
    # Resolve and record the exact public model revisions used for this run.
    # Inject pinned instances into the existing services, not alternate ranking implementations.
    embedding_revision = source_revision(EMBEDDING_MODEL)
    reranker_revision = source_revision(RERANKER_MODEL)
    from sentence_transformers import SentenceTransformer, CrossEncoder
    embedding_service._local_model = SentenceTransformer(
        EMBEDDING_MODEL, revision=embedding_revision, device="cpu"
    )
    from app.services import reranker_service
    reranker_service.model = CrossEncoder(RERANKER_MODEL, revision=reranker_revision, device="cpu")
    assert settings.embedding_provider == "local"
    assert settings.database_url == DSN
    chunks = [(course["course_id"], chunk) for course in data["courses"] for chunk in course["chunks"]]
    started = perf_counter()
    embeddings = embedding_service.create_embeddings([chunk["content"] for _, chunk in chunks])
    index_embedding_ms = (perf_counter() - started) * 1000
    if len(embeddings) != len(chunks) or any(len(v) != 384 for v in embeddings):
        raise RuntimeError("Unexpected fixture embedding dimensions")
    id_to_label = {fixture_uuid(chunk["id"]): chunk["id"] for _, chunk in chunks}
    course_labels = {c["course_id"]: {chunk["id"] for chunk in c["chunks"]} for c in data["courses"]}
    rows = {name: [] for name in METHODS}
    conversation_results = []
    with psycopg.connect(DSN, autocommit=True, connect_timeout=5) as conn:
        # Only a disposable DB with the exact benchmark identity is accepted.
        identity = conn.execute("SELECT current_database(), current_user").fetchone()
        if identity != ("campusai_eval", "campusai_eval"):
            raise RuntimeError("Refusing to touch a non-benchmark database")
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(conn)
        conn.execute("CREATE TEMP TABLE documents (id uuid PRIMARY KEY, filename text NOT NULL, course_id uuid NOT NULL, status text NOT NULL)")
        conn.execute("""CREATE TEMP TABLE document_chunks (
            id uuid PRIMARY KEY, document_id uuid NOT NULL, course_id uuid NOT NULL,
            page_number int NOT NULL, chunk_index int NOT NULL, content text NOT NULL,
            embedding vector(384) NOT NULL
        )""")
        for (course_id, chunk), vector in zip(chunks, embeddings):
            document_id = fixture_uuid(course_id + "/" + chunk["filename"])
            conn.execute("INSERT INTO documents VALUES (%s, %s, %s, 'ready') ON CONFLICT DO NOTHING",
                         (document_id, chunk["filename"], fixture_uuid(course_id)))
            conn.execute("INSERT INTO document_chunks VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (fixture_uuid(chunk["id"]), document_id, fixture_uuid(course_id),
                          chunk["page_number"], 0, chunk["content"], np.asarray(vector, dtype=np.float32)))
        # Decoys share the first chunk's text and embedding, but are ineligible.
        first_course, first_chunk = chunks[0]
        first_vector = np.asarray(embeddings[0], dtype=np.float32)
        for label, document_course, status in (
            ("processing-decoy", first_course, "processing"),
            ("mismatched-course-decoy", data["courses"][1]["course_id"], "ready"),
        ):
            doc_id = fixture_uuid(label + "-doc")
            conn.execute("INSERT INTO documents VALUES (%s,%s,%s,%s)",
                         (doc_id,label,fixture_uuid(document_course),status))
            conn.execute("INSERT INTO document_chunks VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (fixture_uuid(label),doc_id,fixture_uuid(first_course),1,0,
                          first_chunk["content"],first_vector))
        conn.execute("ANALYZE document_chunks")
        db_version = conn.execute("SELECT version()").fetchone()[0]
        vector_version = conn.execute("SELECT extversion FROM pg_extension WHERE extname='vector'").fetchone()[0]

        @contextmanager
        def local_connection():
            yield conn

        def retrieve(method, item, vector):
            course_id = fixture_uuid(item["course_id"])
            question = item["question"]
            if method == "vector":
                return repository.retrieve_vector_chunks(course_id, vector, limit=5)
            if method in ("keyword_strict", "keyword"):
                return repository.retrieve_keyword_chunks(course_id, question, limit=5,
                                                          relaxed=method == "keyword")
            if method in ("hybrid_legacy", "hybrid"):
                return repository.retrieve_hybrid_chunks(course_id, question, vector, limit=5,
                                                         relaxed_keyword=method == "hybrid")
            ranked = repository.retrieve_reranked_chunks(course_id, question, vector, limit=5,
                                                        relaxed_keyword=method != "reranked_legacy",
                                                        candidate_limit=10 if method == "reranked_10" else 20)
            if any("reranker_score" not in row for row in ranked):
                raise RuntimeError("Reranker fallback is not allowed in the benchmark")
            return ranked

        with patch.object(repository, "get_connection", local_connection):
            eligible = repository.retrieve_vector_chunks(fixture_uuid(first_course), embeddings[0], limit=100)
            assert {row["chunk_id"] for row in eligible} <= set(id_to_label)
            eligible = repository.retrieve_keyword_chunks(fixture_uuid(first_course), first_chunk["content"], limit=100)
            assert {row["chunk_id"] for row in eligible} <= set(id_to_label)
            print("Ready-document and document/course consistency checks passed.")
            # Exclude model load and one warm-up retrieval per method from latency.
            warm = data["queries"][0]
            warm_vector = embedding_service.create_embedding(warm["question"])
            for method in METHODS:
                retrieve(method, warm, warm_vector)

            for index, item in enumerate(data["queries"]):
                measurements = {name: {"query_id": item["id"], "course_id": item["course_id"],
                                       "relevant_ids": item["relevant_ids"], "retrieval_ms": [],
                                       "total_ms": []} for name in METHODS}
                for rep in range(repeats):
                    start = perf_counter()
                    vector = embedding_service.create_embedding(item["question"])
                    embedding_ms = (perf_counter() - start) * 1000
                    # Rotate order to reduce systematic cache/order bias.
                    offset = (index + rep) % len(METHODS)
                    for method in METHODS[offset:] + METHODS[:offset]:
                        start = perf_counter()
                        results = retrieve(method, item, vector)
                        elapsed = (perf_counter() - start) * 1000
                        ids = [id_to_label[result["chunk_id"]] for result in results]
                        if len(ids) != len(set(ids)) or not set(ids) <= course_labels[item["course_id"]]:
                            raise RuntimeError(f"Duplicate result or cross-course leakage: {item['id']}")
                        row = measurements[method]
                        row["retrieval_ms"].append(elapsed)
                        row["total_ms"].append(elapsed + (0 if method.startswith("keyword") else embedding_ms))
                        if rep == 0:
                            row["ranked_ids"] = ids
                            row["metrics"] = {str(k): score_ranking(ids, set(item["relevant_ids"]), k) for k in KS}
                        elif ids != row["ranked_ids"]:
                            row["ranking_changed_across_repeats"] = True
                for method in METHODS:
                    rows[method].append(measurements[method])


            # Same-run synthetic follow-up comparison, using the actual context builder and retriever.
            from app.services.conversation_service import ConversationTurn, build_context
            cases = [
                ("algorithms", "What is breadth-first search (BFS)?", "What is its running time?", ["bfs-complexity"]),
                ("algorithms", "Explain Dijkstra's algorithm.", "Which data structure does it use?", ["dijkstra"]),
                ("algorithms", "What is quicksort?", "Why can it be slow?", ["quick-sort"]),
                ("databases", "Explain write-ahead logging.", "How does it help after a crash?", ["wal"]),
                ("databases", "Explain multiversion concurrency control.", "How does it avoid blocking?", ["mvcc"]),
                ("databases", "What is a B-tree index?", "Can it support range searches?", ["btree"]),
            ]
            for course, anchor, question, relevant in cases:
                prior = [ConversationTurn(question=anchor, answer="")]
                contextual, _, mode = build_context(question, prior)
                assert mode == "followup"
                item = {"course_id":course, "question":question}
                result = {"course_id":course,"anchor":anchor,"question":question,"relevant_ids":relevant}
                for name, text in (("standalone",question),("contextual",contextual)):
                    start = perf_counter()
                    vector = embedding_service.create_embedding(text)
                    hits = retrieve("reranked_10", {**item,"question":text}, vector)
                    labels = [id_to_label[hit["chunk_id"]] for hit in hits]
                    assert set(labels) <= course_labels[course]
                    result[name] = {"ranked_ids":labels, "recall@5":score_ranking(labels,set(relevant),5)["recall"],
                                    "elapsed_ms":(perf_counter()-start)*1000}
                conversation_results.append(result)

    try:
        commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        commit = "unavailable"
    report = {
        "schema_version": 3,
        "conversation": conversation_results,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_commit": commit,
        "corpus_version": data["version"], "corpus_sha256": checksum,
        "course_count": len(data["courses"]), "chunk_count": len(chunks),
        "query_count": len(data["queries"]), "repeats": repeats,
        "embedding": {"model": EMBEDDING_MODEL, "revision": embedding_revision,
                      "dimension": 384, "fixture_encoding_ms": index_embedding_ms},
        "reranker": {"model": RERANKER_MODEL, "revision": reranker_revision},
        "environment": {"python": platform.python_version(), "platform": platform.platform(),
                        "postgres": db_version, "pgvector": vector_version,
                        "torch": importlib.metadata.version("torch"),
                        "sentence_transformers": importlib.metadata.version("sentence-transformers"),
                        "cpu_threads": 2},
        "summary": {name: summarize(items, KS) for name, items in rows.items()},
        "by_query": rows,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--report", type=Path, default=Path("benchmark-report.json"))
    args = parser.parse_args()
    report = run(args.repeats)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, indent=2) + "\n")
    print(f"Corpus: {report['query_count']} queries / {report['chunk_count']} chunks / {report['course_count']} courses")
    print("Method            Recall@1 Recall@5 Hit@5 MRR@5 nDCG@5 p50 ms* p95 ms*")
    for method, m in report["summary"].items():
        print(f"{method:17} {m['recall@1']:8.3f} {m['recall@5']:8.3f} {m['hit_rate@5']:5.3f} "
              f"{m['mrr@5']:5.3f} {m['ndcg@5']:6.3f} {m['with_embedding_p50_ms']:7.1f} {m['with_embedding_p95_ms']:7.1f}")
    print("*Warm retrieval + local query embedding when required; excludes generation, model load and connection creation.")
    print(f"Report: {args.report}")
    # Compare within the same run and model revision, not across runner hardware.
    baseline = report["summary"]
    if baseline["keyword"]["recall@5"] <= baseline["keyword_strict"]["recall@5"]:
        raise SystemExit("Regression gate: relaxed keyword search failed to improve recall")
    for new, old in (("hybrid", "hybrid_legacy"), ("hybrid_reranked", "reranked_legacy")):
        if baseline[new]["recall@5"] + 1e-9 < baseline[old]["recall@5"]:
            raise SystemExit(f"Regression gate: {new} reduced Recall@5 against {old}")
    if baseline["reranked_10"]["recall@5"] + 1e-9 < baseline["hybrid_reranked"]["recall@5"]:
        raise SystemExit("Regression gate: compact reranking reduced Recall@5")
    print("Phase 4 retrieval regression gates passed, including compact reranking.")
    for mode in ("standalone","contextual"):
        values = [row[mode]["recall@5"] for row in report["conversation"]]
        print(f"Conversation {mode}: Recall@5={sum(values)/len(values):.3f} on {len(values)} synthetic follow-ups")


if __name__ == "__main__":
    main()
