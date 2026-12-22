"""Deterministic Information Retrieval evaluation metrics (stdlib only).

All ranking metrics deduplicate doc IDs while preserving first occurrence so
repeated chunks from the same document cannot inflate Recall@k or nDCG@k.

Strictly separates:
- Hit@k:    1 if any relevant item (gain > 0) appears in top k, else 0.
- Recall@k: fraction of all unique relevant items (gain > 0) in top k.
- MRR:      1 / rank of first relevant item (optional cutoff k).
- nDCG@k:   DCG@k / IDCG@k using gain = 2^rel - 1 and discount = log2(rank + 1).
"""

from __future__ import annotations

from collections import defaultdict
import math
from typing import Mapping, Sequence


def deduplicate_ranked_ids(ranked_ids: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    unique: list[str] = []
    for doc_id in ranked_ids:
        if doc_id not in seen:
            seen.add(doc_id)
            unique.append(doc_id)
    return unique


def positive_relevant_ids(relevance: Mapping[str, float | int]) -> set[str]:
    return {doc_id for doc_id, score in relevance.items() if score > 0}


def hit_at_k(
    ranked_ids: Sequence[str],
    relevance: Mapping[str, float | int],
    k: int,
) -> int:
    if k <= 0:
        return 0
    relevant = positive_relevant_ids(relevance)
    if not relevant:
        return 0
    top_k = deduplicate_ranked_ids(ranked_ids)[:k]
    return int(any(doc_id in relevant for doc_id in top_k))


def recall_at_k(
    ranked_ids: Sequence[str],
    relevance: Mapping[str, float | int],
    k: int,
) -> float:
    if k <= 0:
        return 0.0
    relevant = positive_relevant_ids(relevance)
    if not relevant:
        return 0.0
    top_k = deduplicate_ranked_ids(ranked_ids)[:k]
    matched = sum(1 for doc_id in top_k if doc_id in relevant)
    return matched / len(relevant)


def reciprocal_rank(
    ranked_ids: Sequence[str],
    relevance: Mapping[str, float | int],
    k: int | None = None,
) -> float:
    relevant = positive_relevant_ids(relevance)
    if not relevant:
        return 0.0
    deduped = deduplicate_ranked_ids(ranked_ids)
    if k is not None:
        if k <= 0:
            return 0.0
        deduped = deduped[:k]
    for rank, doc_id in enumerate(deduped, start=1):
        if doc_id in relevant:
            return 1.0 / rank
    return 0.0


def dcg_at_k(
    ranked_ids: Sequence[str],
    relevance: Mapping[str, float | int],
    k: int,
) -> float:
    if k <= 0:
        return 0.0
    top_k = deduplicate_ranked_ids(ranked_ids)[:k]
    total = 0.0
    for rank, doc_id in enumerate(top_k, start=1):
        gain = max(0.0, float(relevance.get(doc_id, 0.0)))
        if gain > 0.0:
            total += (math.pow(2.0, gain) - 1.0) / math.log2(rank + 1.0)
    return total


def ndcg_at_k(
    ranked_ids: Sequence[str],
    relevance: Mapping[str, float | int],
    k: int,
) -> float:
    if k <= 0:
        return 0.0
    ideal_gains = sorted(
        (float(v) for v in relevance.values() if v > 0),
        reverse=True,
    )[:k]
    if not ideal_gains:
        return 0.0
    idcg = sum(
        (math.pow(2.0, gain) - 1.0) / math.log2(rank + 1.0)
        for rank, gain in enumerate(ideal_gains, start=1)
    )
    if idcg == 0.0:
        return 0.0
    return dcg_at_k(ranked_ids, relevance, k) / idcg


def summarize_latency_ms(samples: Sequence[float]) -> dict[str, float | int]:
    """Compute latency percentiles (ms) using linear interpolation."""
    if not samples:
        return {"count": 0, "mean": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "max": 0.0}
    ordered = sorted(float(s) for s in samples)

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


def _aggregate_bucket(
    query_scores: list[dict],
    k_values: Sequence[int],
) -> dict:
    n = len(query_scores)
    if n == 0:
        return {"query_count": 0, "hit_at_k": {}, "recall_at_k": {}, "ndcg_at_k": {}, "mrr": 0.0}
    return {
        "query_count": n,
        "hit_at_k": {
            str(k): round(sum(q["hit"][k] for q in query_scores) / n, 6)
            for k in k_values
        },
        "recall_at_k": {
            str(k): round(sum(q["recall"][k] for q in query_scores) / n, 6)
            for k in k_values
        },
        "ndcg_at_k": {
            str(k): round(sum(q["ndcg"][k] for q in query_scores) / n, 6)
            for k in k_values
        },
        "mrr": round(sum(q["rr"] for q in query_scores) / n, 6),
    }


def evaluate_ranking(
    ranked_by_query: Mapping[str, Sequence[str]],
    qrels: Mapping[str, Mapping[str, float | int]],
    k_values: Sequence[int] = (1, 3, 5, 10),
    latencies_ms: Sequence[float] | None = None,
    query_categories: Mapping[str, str] | None = None,
    query_scores_by_id: Mapping[str, Sequence[float]] | None = None,
    hard_negatives_by_query: Mapping[str, Sequence[str]] | None = None,
) -> dict:
    """Evaluate ranked results separating answerable vs unanswerable queries.

    Unanswerable queries (empty or all-zero qrels) are excluded from Hit@k,
    Recall@k, MRR, and nDCG@k denominators and summarized separately.
    """
    max_k = max(k_values)
    answerable_records: list[dict] = []
    by_category: dict[str, list[dict]] = defaultdict(list)
    unanswerable_top_scores: list[float] = []
    unanswerable_count = 0
    hard_neg_hits_at_1 = 0
    hard_neg_total = 0

    for query_id, rel in qrels.items():
        ranked_ids = ranked_by_query.get(query_id, [])
        if not positive_relevant_ids(rel):
            unanswerable_count += 1
            if query_scores_by_id is not None:
                scores = query_scores_by_id.get(query_id, [])
                unanswerable_top_scores.append(float(scores[0]) if scores else 0.0)
            continue

        record = {
            "query_id": query_id,
            "hit": {k: hit_at_k(ranked_ids, rel, k) for k in k_values},
            "recall": {k: recall_at_k(ranked_ids, rel, k) for k in k_values},
            "ndcg": {k: ndcg_at_k(ranked_ids, rel, k) for k in k_values},
            "rr": reciprocal_rank(ranked_ids, rel, k=max_k),
        }
        answerable_records.append(record)

        if query_categories is not None:
            cat = query_categories.get(query_id, "uncategorized")
            by_category[cat].append(record)

        if hard_negatives_by_query and query_id in hard_negatives_by_query:
            neg_set = set(hard_negatives_by_query[query_id])
            if neg_set:
                hard_neg_total += 1
                deduped = deduplicate_ranked_ids(ranked_ids)
                if deduped and deduped[0] in neg_set:
                    hard_neg_hits_at_1 += 1

    result = {
        "answerable": _aggregate_bucket(answerable_records, k_values),
        "unanswerable": {
            "query_count": unanswerable_count,
            "top1_score_summary": (
                summarize_latency_ms(unanswerable_top_scores)
                if unanswerable_top_scores
                else None
            ),
        },
        "mrr_cutoff_k": max_k,
        "by_category": {
            cat: _aggregate_bucket(records, k_values)
            for cat, records in sorted(by_category.items())
        },
        "hard_negative_top1_error_rate": (
            round(hard_neg_hits_at_1 / hard_neg_total, 6)
            if hard_neg_total > 0
            else None
        ),
        "hard_negative_evaluated_queries": hard_neg_total,
        "latency_ms": summarize_latency_ms(latencies_ms or []),
    }
    return result
