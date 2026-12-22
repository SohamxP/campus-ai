import argparse
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import subprocess
import sys
import time


DATASET_PATH = Path(__file__).parent / "questions.json"
DEFAULT_EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"
DEFAULT_RERANKER_MODEL = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def expected_page_pairs(expected_sources: list[dict]) -> set[tuple[str, int]]:
    """Return unique (filename, page_number) relevance targets."""
    pairs: set[tuple[str, int]] = set()
    for source in expected_sources:
        filename = source["filename"]
        for page in source["pages"]:
            pairs.add((filename, page))
    return pairs


def is_relevant(result: dict, expected_sources: list[dict]) -> bool:
    return (result["filename"], result["page_number"]) in expected_page_pairs(
        expected_sources
    )


def hit_at_k(
    results: list[dict],
    expected_sources: list[dict],
    k: int,
) -> int:
    """Binary Hit@k: 1 if any relevant (filename, page) appears in results[:k]."""
    if k <= 0:
        return 0
    targets = expected_page_pairs(expected_sources)
    if not targets:
        return 0
    return int(
        any(
            (result["filename"], result["page_number"]) in targets
            for result in results[:k]
        )
    )


def recall_at_k(
    results: list[dict],
    expected_sources: list[dict],
    k: int,
) -> float:
    """True Recall@k: fraction of unique relevant (filename, page) pairs in results[:k]."""
    if k <= 0:
        return 0.0
    targets = expected_page_pairs(expected_sources)
    if not targets:
        return 0.0
    matched = {
        (result["filename"], result["page_number"])
        for result in results[:k]
        if (result["filename"], result["page_number"]) in targets
    }
    return len(matched) / len(targets)


def reciprocal_rank(
    results: list[dict],
    expected_sources: list[dict],
) -> float:
    targets = expected_page_pairs(expected_sources)
    if not targets:
        return 0.0
    for rank, result in enumerate(results, start=1):
        if (result["filename"], result["page_number"]) in targets:
            return 1.0 / rank
    return 0.0


def summarize_latency_ms(samples: list[float]) -> dict[str, float | int]:
    """Compute summary latency percentiles using linear interpolation."""
    if not samples:
        return {"count": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    ordered = sorted(samples)

    def percentile(pct: float) -> float:
        if len(ordered) == 1:
            return ordered[0]
        pos = (pct / 100.0) * (len(ordered) - 1)
        lo = math.floor(pos)
        hi = math.ceil(pos)
        if lo == hi:
            return ordered[lo]
        frac = pos - lo
        return ordered[lo] + frac * (ordered[hi] - ordered[lo])

    return {
        "count": len(ordered),
        "mean": round(sum(ordered) / len(ordered), 3),
        "p50": round(percentile(50), 3),
        "p95": round(percentile(95), 3),
        "p99": round(percentile(99), 3),
        "max": round(ordered[-1], 3),
    }


def _git_head() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
    except Exception:
        return None


def _resolve_cached_hf_revision(model_id: str) -> str | None:
    cache_dir = (
        Path.home()
        / ".cache"
        / "huggingface"
        / "hub"
        / f"models--{model_id.replace('/', '--')}"
        / "snapshots"
    )
    if not cache_dir.is_dir():
        return None
    snapshots = sorted(p.name for p in cache_dir.iterdir() if p.is_dir())
    return snapshots[-1] if snapshots else None


def evaluate(
    course_id: str,
    dataset_path: Path = DATASET_PATH,
    output_json: Path | None = None,
    k_values: tuple[int, ...] = (1, 3, 5),
):
    # Legacy evaluation uses the configured database and embedding provider.
    # For a credential-free benchmark, use evaluation.phase3.run or evaluation.run_benchmark instead.
    from app.db.database import get_connection
    from app.db.retrieval_repository import (
        retrieve_hybrid_chunks,
        retrieve_reranked_chunks,
        retrieve_vector_chunks,
    )
    from app.services.embedding_service import create_embedding

    with open(dataset_path, encoding="utf-8") as file:
        questions = json.load(file)

    max_k = max(k_values)

    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SHOW server_version")
            pg_version = cur.fetchone()[0]
            cur.execute(
                "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
            )
            row = cur.fetchone()
            pgvector_version = row[0] if row else None

    systems = {
        name: {
            "hit": {k: [] for k in k_values},
            "recall": {k: [] for k in k_values},
            "rr": [],
            "embed_ms": [],
            "retrieve_ms": [],
            "total_ms": [],
        }
        for name in ("Vector retrieval", "Hybrid retrieval", "Hybrid + reranker")
    }

    per_query_records = []

    print()
    print("CampusAI Retrieval Evaluation")
    print("=" * 70)
    print(f"Dataset:             {dataset_path}")
    print(f"Questions evaluated: {len(questions)}")
    print("Metric definitions:  Hit@k = any relevant (filename, page) in top k;")
    print("                     Recall@k = fraction of unique relevant (filename, page) pairs in top k")
    print()

    for number, item in enumerate(questions, start=1):
        question = item["question"]
        expected_sources = item["expected_sources"]

        embed_start = time.perf_counter()
        embedding = create_embedding(question)
        embed_ms = (time.perf_counter() - embed_start) * 1000.0

        retrievers = {
            "Vector retrieval": lambda: retrieve_vector_chunks(
                course_id=course_id,
                query_embedding=embedding,
                limit=max_k,
            ),
            "Hybrid retrieval": lambda: retrieve_hybrid_chunks(
                course_id=course_id,
                question=question,
                query_embedding=embedding,
                limit=max_k,
            ),
            "Hybrid + reranker": lambda: retrieve_reranked_chunks(
                course_id=course_id,
                question=question,
                query_embedding=embedding,
                limit=max_k,
            ),
        }

        query_entry = {
            "number": number,
            "question": question,
            "expected_sources": expected_sources,
            "embed_ms": round(embed_ms, 3),
            "systems": {},
        }

        print(f"{number}. {question}")
        expected_display = [
            f'{source["filename"]}: {source["pages"]}'
            for source in expected_sources
        ]
        print(f"   Expected: {expected_display}")

        for system_name, fn in retrievers.items():
            ret_start = time.perf_counter()
            results = fn()
            ret_ms = (time.perf_counter() - ret_start) * 1000.0
            total_ms = embed_ms + ret_ms

            hits = {k: hit_at_k(results, expected_sources, k) for k in k_values}
            recalls = {k: recall_at_k(results, expected_sources, k) for k in k_values}
            rr = reciprocal_rank(results, expected_sources)

            bucket = systems[system_name]
            for k in k_values:
                bucket["hit"][k].append(hits[k])
                bucket["recall"][k].append(recalls[k])
            bucket["rr"].append(rr)
            bucket["embed_ms"].append(embed_ms)
            bucket["retrieve_ms"].append(ret_ms)
            bucket["total_ms"].append(total_ms)

            returned = [
                f'{result["filename"]}:p{result["page_number"]}'
                for result in results
            ]
            query_entry["systems"][system_name] = {
                "returned": returned,
                "hit": hits,
                "recall": recalls,
                "rr": rr,
                "retrieve_ms": round(ret_ms, 3),
                "total_ms": round(total_ms, 3),
            }
            print(f"   {system_name:<19} {returned} ({ret_ms:.1f} ms)")

        per_query_records.append(query_entry)
        print()

    summary = {}
    print("=" * 70)
    for system_name, metrics in systems.items():
        print(system_name)
        hit_summary = {}
        recall_summary = {}
        for k in k_values:
            hit_val = sum(metrics["hit"][k]) / len(metrics["hit"][k])
            recall_val = sum(metrics["recall"][k]) / len(metrics["recall"][k])
            hit_summary[str(k)] = round(hit_val, 6)
            recall_summary[str(k)] = round(recall_val, 6)
            print(f"Hit@{k}:    {hit_val:.2%}")
            print(f"Recall@{k}: {recall_val:.2%}")

        mrr = sum(metrics["rr"]) / len(metrics["rr"])
        ret_lat = summarize_latency_ms(metrics["retrieve_ms"])
        tot_lat = summarize_latency_ms(metrics["total_ms"])
        print(f"MRR:      {mrr:.3f}")
        print(
            f"Retrieve latency (ms): p50={ret_lat['p50']} p95={ret_lat['p95']} p99={ret_lat['p99']}"
        )
        print(
            f"Total latency (ms):    p50={tot_lat['p50']} p95={tot_lat['p95']} p99={tot_lat['p99']}"
        )
        print()

        summary[system_name] = {
            "hit_at_k": hit_summary,
            "recall_at_k": recall_summary,
            "mrr": round(mrr, 6),
            "embed_ms": summarize_latency_ms(metrics["embed_ms"]),
            "retrieve_ms": ret_lat,
            "total_ms": tot_lat,
        }

    report = {
        "schema_version": 1,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "git_head": _git_head(),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "postgres_version": pg_version,
            "pgvector_version": pgvector_version,
        },
        "models": {
            "embedding": {
                "name": DEFAULT_EMBEDDING_MODEL,
                "cached_revision": _resolve_cached_hf_revision(DEFAULT_EMBEDDING_MODEL),
            },
            "reranker": {
                "name": DEFAULT_RERANKER_MODEL,
                "cached_revision": _resolve_cached_hf_revision(DEFAULT_RERANKER_MODEL),
            },
        },
        "dataset": {
            "path": str(dataset_path),
            "question_count": len(questions),
            "course_id": course_id,
            "label_granularity": "filename + page_number",
            "metric_definitions": {
                "hit_at_k": "binary: 1 if any expected (filename, page_number) is in top k",
                "recall_at_k": "fraction of unique expected (filename, page_number) pairs in top k",
                "mrr": "mean reciprocal rank of first matching expected (filename, page_number)",
                "timing_boundaries": {
                    "embed_ms": "wall-clock time for query embedding creation (perf_counter)",
                    "retrieve_ms": "wall-clock time for DB retrieval (+ reranking when applicable), excluding query embedding",
                    "total_ms": "embed_ms + retrieve_ms per query",
                },
            },
        },
        "summary": summary,
        "queries": per_query_records,
    }

    if output_json is not None:
        output_json.parent.mkdir(parents=True, exist_ok=True)
        output_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote raw results to {output_json}")

    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Evaluate CampusAI retrieval pipelines against a labeled question set."
    )
    parser.add_argument("--course-id", required=True)
    parser.add_argument("--dataset", type=Path, default=DATASET_PATH)
    parser.add_argument("--output-json", type=Path, default=None)
    args = parser.parse_args()

    evaluate(
        course_id=args.course_id,
        dataset_path=args.dataset,
        output_json=args.output_json,
    )
