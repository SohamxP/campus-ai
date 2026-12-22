import json
import math
from pathlib import Path

from evaluation.metrics import (
    dcg_at_k,
    evaluate_ranking,
    hit_at_k,
    ndcg_at_k,
    recall_at_k,
    reciprocal_rank,
    summarize_latency_ms,
)
from evaluation.run_benchmark import BM25Index


REPO_ROOT = Path(__file__).resolve().parents[2]
SYNTHETIC_DIR = REPO_ROOT / "benchmarks" / "datasets" / "campus_synthetic"


def test_hit_recall_and_mrr_distinction():
    relevance = {"d1": 2, "d2": 1, "d3": 1}
    ranked = ["x", "d2", "y", "d1", "z"]

    assert hit_at_k(ranked, relevance, 1) == 0
    assert math.isclose(recall_at_k(ranked, relevance, 1), 0.0)

    assert hit_at_k(ranked, relevance, 2) == 1
    assert math.isclose(recall_at_k(ranked, relevance, 2), 1 / 3)

    assert hit_at_k(ranked, relevance, 5) == 1
    assert math.isclose(recall_at_k(ranked, relevance, 5), 2 / 3)

    assert math.isclose(reciprocal_rank(ranked, relevance), 0.5)
    assert math.isclose(reciprocal_rank(ranked, relevance, k=1), 0.0)


def test_dcg_and_ndcg_exact_graded_values():
    relevance = {"a": 2, "b": 1}
    # Order [b, x, a]:
    # DCG@3 = (2^1-1)/log2(2) + 0 + (2^2-1)/log2(4) = 1.0 + 1.5 = 2.5
    # IDCG@3 = (2^2-1)/log2(2) + (2^1-1)/log2(3) = 3.0 + 1/log2(3)
    expected_dcg = 1.0 + 3.0 / math.log2(4.0)
    expected_idcg = 3.0 + 1.0 / math.log2(3.0)

    assert math.isclose(dcg_at_k(["b", "x", "a"], relevance, 3), expected_dcg, rel_tol=1e-9)
    assert math.isclose(
        ndcg_at_k(["b", "x", "a"], relevance, 3),
        expected_dcg / expected_idcg,
        rel_tol=1e-9,
    )
    assert math.isclose(ndcg_at_k(["a", "b"], relevance, 2), 1.0, rel_tol=1e-9)
    assert ndcg_at_k(["x", "y"], relevance, 2) == 0.0


def test_duplicate_doc_ids_cannot_inflate_metrics():
    relevance = {"a": 2, "b": 1}
    ranked = ["a", "a", "a", "b"]

    assert math.isclose(recall_at_k(ranked, relevance, 2), 1.0)
    assert math.isclose(recall_at_k(ranked, relevance, 1), 0.5)
    # Deduplicated top-2 is ["a", "b"] (ideal), not double-counting "a".
    assert math.isclose(ndcg_at_k(ranked, relevance, 2), 1.0, rel_tol=1e-9)
    assert math.isclose(ndcg_at_k(["a", "a", "a"], relevance, 3), 3.0 / (3.0 + 1.0 / math.log2(3.0)))


def test_evaluate_ranking_separates_unanswerable_and_tracks_hard_negatives():
    qrels = {
        "q1": {"d1": 2},
        "q2": {"d2": 1, "d3": 1},
        "q_un": {},
    }
    ranked = {
        "q1": ["hn1", "d1"],
        "q2": ["d2", "d3"],
        "q_un": ["d1"],
    }
    scores = {
        "q1": [5.0, 4.0],
        "q2": [6.0, 5.0],
        "q_un": [1.2],
    }
    cats = {"q1": "hard_negative", "q2": "multi_passage", "q_un": "unanswerable"}
    hard_negs = {"q1": ["hn1"]}

    report = evaluate_ranking(
        ranked_by_query=ranked,
        qrels=qrels,
        k_values=(1, 2),
        latencies_ms=[1.0, 2.0, 3.0],
        query_categories=cats,
        query_scores_by_id=scores,
        hard_negatives_by_query=hard_negs,
    )

    assert report["answerable"]["query_count"] == 2
    assert report["unanswerable"]["query_count"] == 1
    assert math.isclose(report["answerable"]["hit_at_k"]["1"], 0.5)
    assert math.isclose(report["answerable"]["hit_at_k"]["2"], 1.0)
    assert math.isclose(report["answerable"]["recall_at_k"]["1"], 0.25)
    assert math.isclose(report["answerable"]["mrr"], 0.75)
    assert math.isclose(report["hard_negative_top1_error_rate"], 1.0)
    assert math.isclose(report["unanswerable"]["top1_score_summary"]["p50"], 1.2)
    assert "hard_negative" in report["by_category"]
    assert "multi_passage" in report["by_category"]
    assert "unanswerable" not in report["by_category"]
    assert math.isclose(report["latency_ms"]["p50"], 2.0)


def test_bm25_index_prefers_exact_identifier_match():
    idx = BM25Index(
        doc_ids=["d1", "d2"],
        texts=[
            "Generic database retry guidance for failed queries.",
            "Retry SQLSTATE 40001 and SQLSTATE 40P01 with exponential backoff.",
        ],
    )
    hits = idx.search("SQLSTATE 40P01", top_k=2)
    assert hits[0][0] == "d2"
    assert hits[0][1] > 0.0


def test_synthetic_dataset_integrity_and_split_isolation():
    assert SYNTHETIC_DIR.is_dir(), "Run build_synthetic_dataset.py first"
    corpus = [
        json.loads(line)
        for line in (SYNTHETIC_DIR / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    doc_ids = {d["doc_id"] for d in corpus}
    assert len(doc_ids) == len(corpus)

    expected_categories = {
        "multi_passage",
        "hard_negative",
        "paraphrase",
        "exact_term",
        "table",
        "multi_hop",
        "unanswerable",
    }

    split_qids = {}
    for split in ("dev", "test"):
        queries = [
            json.loads(line)
            for line in (SYNTHETIC_DIR / f"queries_{split}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
            if line.strip()
        ]
        qrels = json.loads((SYNTHETIC_DIR / f"qrels_{split}.json").read_text(encoding="utf-8"))
        split_qids[split] = {q["query_id"] for q in queries}
        assert {q["category"] for q in queries} == expected_categories
        for q in queries:
            rel = qrels[q["query_id"]]
            assert q["label_source"] == "author_synthetic_unverified"
            if q["category"] == "unanswerable":
                assert rel == {}
            else:
                assert len(rel) >= 1
                assert all(did in doc_ids for did in rel)

    assert split_qids["dev"].isdisjoint(split_qids["test"])


def test_summarize_latency_ms_linear_interpolation():
    stats = summarize_latency_ms([5.0, 15.0, 25.0, 35.0])
    assert stats["count"] == 4
    assert math.isclose(stats["p50"], 20.0)
    assert math.isclose(stats["p95"], 33.5)
