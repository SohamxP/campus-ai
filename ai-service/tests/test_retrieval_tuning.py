import math
from pathlib import Path

from evaluation.retrieval_components import (
    compute_pareto_frontier,
    max_pool_by_doc,
    render_pareto_svg,
    rrf_fuse,
)


def test_rrf_fuse_weighted_and_unweighted():
    vec = [("A", 0.9), ("B", 0.8), ("C", 0.7)]
    bm25 = [("B", 8.0), ("D", 7.0), ("A", 5.0)]

    fused = rrf_fuse([vec, bm25], k_rrf=60, top_k=3)
    assert [d for d, _ in fused] == ["B", "A", "D"]
    assert math.isclose(fused[0][1], 1 / 62 + 1 / 61, rel_tol=1e-9)

    heavy_vec = rrf_fuse([vec, bm25], weights=[0.9, 0.1], k_rrf=60, top_k=2)
    assert heavy_vec[0][0] == "A"


def test_max_pool_by_doc_keeps_highest_chunk_score():
    chunk_hits = [("d1#0", 0.4), ("d2#0", 0.7), ("d1#1", 0.9), ("d2#1", 0.2)]
    mapping = {"d1#0": "d1", "d1#1": "d1", "d2#0": "d2", "d2#1": "d2"}
    pooled = max_pool_by_doc(chunk_hits, mapping, top_k=5)
    assert pooled == [("d1", 0.9), ("d2", 0.7)]


def test_compute_pareto_frontier_filters_dominated_points():
    pts = [
        {"name": "bm25", "p95_ms": 5.0, "ndcg10": 0.65},
        {"name": "slow_worse", "p95_ms": 50.0, "ndcg10": 0.60},
        {"name": "hybrid", "p95_ms": 20.0, "ndcg10": 0.72},
        {"name": "rerank", "p95_ms": 200.0, "ndcg10": 0.76},
        {"name": "same_lat_worse", "p95_ms": 20.0, "ndcg10": 0.70},
    ]
    front = compute_pareto_frontier(pts)
    assert [p["name"] for p in front] == ["bm25", "hybrid", "rerank"]


def test_render_pareto_svg_writes_valid_svg(tmp_path: Path):
    out = tmp_path / "pareto.svg"
    render_pareto_svg(
        points=[
            {"name": "bm25", "p95_ms": 4.0, "ndcg10": 0.66},
            {"name": "dense", "p95_ms": 15.0, "ndcg10": 0.64},
            {"name": "hybrid+rerank", "p95_ms": 180.0, "ndcg10": 0.73},
        ],
        title="Test Pareto",
        subtitle="Unit test subtitle",
        out_path=out,
    )
    text = out.read_text(encoding="utf-8")
    assert text.startswith("<svg")
    assert "</svg>" in text
    assert "hybrid+rerank" in text
