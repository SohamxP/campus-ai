"""Reproducible retrieval evaluation harness for normalized datasets.

Supports normalized dataset directories containing:
- corpus.jsonl
- queries_{split}.jsonl
- qrels_{split}.json

Milestone 2 ships a stdlib Okapi BM25 baseline to validate the harness end-to-end;
Milestone 3 adds dense, hybrid RRF, and cross-encoder reranking comparisons.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import platform
import re
import sys
import time

from evaluation.metrics import evaluate_ranking


TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_./][a-z0-9]+)*|[a-z0-9]+")


def tokenize(text: str) -> list[str]:
    tokens = []
    for match in TOKEN_RE.findall(text.lower()):
        tokens.append(match)
        if any(sep in match for sep in ("-", "_", ".", "/")):
            parts = [p for p in re.split(r"[-_./]+", match) if p]
            if len(parts) > 1:
                tokens.extend(parts)
    return tokens


class BM25Index:
    """In-memory Okapi BM25 index (stdlib only, deterministic scoring)."""

    def __init__(self, doc_ids: list[str], texts: list[str], k1: float = 1.5, b: float = 0.75):
        self.doc_ids = doc_ids
        self.k1 = k1
        self.b = b
        self.n_docs = len(doc_ids)
        self.doc_lens: list[int] = []
        self.postings: dict[str, list[tuple[int, int]]] = {}

        for idx, text in enumerate(texts):
            counts = Counter(tokenize(text))
            self.doc_lens.append(sum(counts.values()))
            for term, tf in counts.items():
                self.postings.setdefault(term, []).append((idx, tf))

        self.avgdl = sum(self.doc_lens) / self.n_docs if self.n_docs else 0.0
        self.idf = {
            term: math.log(1.0 + (self.n_docs - len(plist) + 0.5) / (len(plist) + 0.5))
            for term, plist in self.postings.items()
        }

    def search(self, query: str, top_k: int = 10) -> list[tuple[str, float]]:
        scores: dict[int, float] = {}
        avgdl = self.avgdl or 1.0
        for term in tokenize(query):
            plist = self.postings.get(term)
            if not plist:
                continue
            idf = self.idf[term]
            for doc_idx, tf in plist:
                dl = self.doc_lens[doc_idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (dl / avgdl))
                scores[doc_idx] = scores.get(doc_idx, 0.0) + idf * (tf * (self.k1 + 1.0) / denom)

        ranked = sorted(scores.items(), key=lambda item: (-item[1], self.doc_ids[item[0]]))
        return [(self.doc_ids[idx], score) for idx, score in ranked[:top_k]]


def load_dataset_split(dataset_dir: Path, split: str):
    corpus_docs = [
        json.loads(line)
        for line in (dataset_dir / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    queries = [
        json.loads(line)
        for line in (dataset_dir / f"queries_{split}.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    qrels = json.loads((dataset_dir / f"qrels_{split}.json").read_text(encoding="utf-8"))
    return corpus_docs, queries, qrels


def run_bm25_eval(
    dataset_dir: Path,
    split: str,
    k_values: tuple[int, ...] = (1, 3, 5, 10),
    k1: float = 1.5,
    b: float = 0.75,
) -> dict:
    corpus_docs, queries, qrels = load_dataset_split(dataset_dir, split)
    doc_ids = [d["doc_id"] for d in corpus_docs]
    texts = [d["text"] for d in corpus_docs]

    build_start = time.perf_counter()
    index = BM25Index(doc_ids, texts, k1=k1, b=b)
    build_ms = (time.perf_counter() - build_start) * 1000.0

    max_k = max(k_values)
    ranked_by_query: dict[str, list[str]] = {}
    scores_by_query: dict[str, list[float]] = {}
    latencies_ms: list[float] = []
    categories: dict[str, str] = {}
    hard_negatives: dict[str, list[str]] = {}

    for item in queries:
        qid = item["query_id"]
        categories[qid] = item.get("category", "uncategorized")
        if item.get("hard_negatives"):
            hard_negatives[qid] = item["hard_negatives"]

        t0 = time.perf_counter()
        hits = index.search(item["question"], top_k=max_k)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        ranked_by_query[qid] = [did for did, _ in hits]
        scores_by_query[qid] = [score for _, score in hits]

    metrics = evaluate_ranking(
        ranked_by_query=ranked_by_query,
        qrels=qrels,
        k_values=k_values,
        latencies_ms=latencies_ms,
        query_categories=categories,
        query_scores_by_id=scores_by_query,
        hard_negatives_by_query=hard_negatives,
    )

    return {
        "schema_version": 1,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
        },
        "dataset_dir": str(dataset_dir),
        "split": split,
        "corpus_size": len(corpus_docs),
        "total_queries": len(queries),
        "retriever": "bm25_okapi_stdlib",
        "params": {"k1": k1, "b": b, "top_k": max_k},
        "index_build_ms": round(build_ms, 3),
        "timing_boundary": "in-memory BM25 query scoring & sorting only (excludes index build)",
        "metrics": metrics,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, required=True)
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--output-json", type=Path, default=None)
    parser.add_argument("--k1", type=float, default=1.5)
    parser.add_argument("--b", type=float, default=0.75)
    args = parser.parse_args()

    report = run_bm25_eval(
        dataset_dir=args.dataset_dir,
        split=args.split,
        k1=args.k1,
        b=args.b,
    )
    if args.output_json is not None:
        args.output_json.parent.mkdir(parents=True, exist_ok=True)
        args.output_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    ans = report["metrics"]["answerable"]
    unans = report["metrics"]["unanswerable"]
    lat = report["metrics"]["latency_ms"]
    print(
        f"{args.dataset_dir.name}/{args.split} | BM25 (k1={args.k1}, b={args.b}) | "
        f"n_ans={ans['query_count']} n_unans={unans['query_count']}"
    )
    print(
        f"  Hit@5={ans['hit_at_k']['5']:.4f} Recall@5={ans['recall_at_k']['5']:.4f} "
        f"nDCG@10={ans['ndcg_at_k']['10']:.4f} MRR@10={ans['mrr']:.4f} "
        f"p50={lat['p50']}ms p95={lat['p95']}ms"
    )


if __name__ == "__main__":
    main()
