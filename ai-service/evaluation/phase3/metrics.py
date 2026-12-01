"""Dependency-free information retrieval metrics (binary chunk-level relevance)."""
from math import log2, ceil
from statistics import mean, median


def score_ranking(ranked_ids: list[str], relevant_ids: set[str], k: int) -> dict[str, float]:
    """Deduplicate predictions without promoting results beyond the original cutoff."""
    if k < 1 or not relevant_ids:
        raise ValueError("k must be positive and at least one relevance label is required")
    seen = set()
    gains = []
    for item in ranked_ids[:k]:
        gains.append(int(item in relevant_ids and item not in seen))
        seen.add(item)
    found = sum(gains)
    dcg = sum(gain / log2(rank + 1) for rank, gain in enumerate(gains, 1))
    ideal = sum(1 / log2(rank + 1) for rank in range(1, min(k, len(relevant_ids)) + 1))
    return {
        "recall": found / len(relevant_ids),
        "precision": found / k,
        "hit_rate": float(found > 0),
        "mrr": next((1 / rank for rank, gain in enumerate(gains, 1) if gain), 0.0),
        "ndcg": dcg / ideal,
    }


def summarize(rows: list[dict], ks=(1, 3, 5)) -> dict:
    if not rows:
        raise ValueError("Cannot summarize an empty benchmark")
    metrics = {}
    for k in ks:
        for metric in ("recall", "precision", "hit_rate", "mrr", "ndcg"):
            metrics[f"{metric}@{k}"] = mean(row["metrics"][str(k)][metric] for row in rows)
    retrieval = sorted(t for row in rows for t in row["retrieval_ms"])
    total = sorted(t for row in rows for t in row["total_ms"])
    for name, times in (("retrieval", retrieval), ("with_embedding", total)):
        metrics[f"{name}_p50_ms"] = median(times)
        metrics[f"{name}_p95_ms"] = times[ceil(0.95 * len(times)) - 1]
    return metrics
