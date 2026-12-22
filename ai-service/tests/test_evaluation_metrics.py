import math

from evaluation.evaluate_retrieval import (
    hit_at_k,
    recall_at_k,
    reciprocal_rank,
    summarize_latency_ms,
)


def _doc(filename: str, page: int) -> dict:
    return {"filename": filename, "page_number": page}


def test_hit_at_k_differs_from_recall_at_k_with_multiple_targets():
    expected = [
        {"filename": "chapter02.pdf", "pages": [7, 8]},
        {"filename": "Handout.pdf", "pages": [1]},
    ]
    results = [
        _doc("other.pdf", 1),
        _doc("chapter02.pdf", 7),
        _doc("other.pdf", 2),
        _doc("Handout.pdf", 1),
        _doc("other.pdf", 3),
    ]

    assert hit_at_k(results, expected, 1) == 0
    assert math.isclose(recall_at_k(results, expected, 1), 0.0)

    # At k=2, 1 of 3 unique expected (filename, page) pairs is retrieved.
    assert hit_at_k(results, expected, 2) == 1
    assert math.isclose(recall_at_k(results, expected, 2), 1 / 3)

    # At k=5, 2 of 3 unique expected pairs are retrieved.
    assert hit_at_k(results, expected, 5) == 1
    assert math.isclose(recall_at_k(results, expected, 5), 2 / 3)


def test_recall_at_k_deduplicates_repeated_chunks_from_same_page():
    expected = [{"filename": "notes.pdf", "pages": [2, 5]}]
    results = [
        _doc("notes.pdf", 2),
        _doc("notes.pdf", 2),
        _doc("notes.pdf", 2),
    ]

    assert hit_at_k(results, expected, 3) == 1
    assert math.isclose(recall_at_k(results, expected, 3), 0.5)


def test_reciprocal_rank_uses_first_relevant_position():
    expected = [{"filename": "chapter03.pdf", "pages": [33]}]
    results = [
        _doc("chapter03.pdf", 10),
        _doc("chapter03.pdf", 20),
        _doc("chapter03.pdf", 33),
        _doc("chapter03.pdf", 33),
    ]

    assert math.isclose(reciprocal_rank(results, expected), 1 / 3)
    assert reciprocal_rank([_doc("other.pdf", 1)], expected) == 0.0


def test_metrics_handle_empty_inputs_and_non_positive_k():
    expected = [{"filename": "a.pdf", "pages": [1]}]

    assert hit_at_k([], expected, 5) == 0
    assert recall_at_k([], expected, 5) == 0.0
    assert hit_at_k([_doc("a.pdf", 1)], expected, 0) == 0
    assert recall_at_k([_doc("a.pdf", 1)], expected, 0) == 0.0
    assert hit_at_k([_doc("a.pdf", 1)], [], 5) == 0
    assert recall_at_k([_doc("a.pdf", 1)], [], 5) == 0.0
    assert reciprocal_rank([], expected) == 0.0
    assert reciprocal_rank([_doc("a.pdf", 1)], []) == 0.0


def test_summarize_latency_ms_percentiles():
    stats = summarize_latency_ms([10.0, 20.0, 30.0, 40.0, 50.0])

    assert stats["count"] == 5
    assert math.isclose(stats["mean"], 30.0)
    assert math.isclose(stats["p50"], 30.0)
    assert math.isclose(stats["p95"], 48.0)
    assert math.isclose(stats["p99"], 49.6)
    assert math.isclose(stats["max"], 50.0)

    empty = summarize_latency_ms([])
    assert empty["count"] == 0
    assert empty["p95"] == 0.0
