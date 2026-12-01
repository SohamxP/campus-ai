import copy
import json
import math

import pytest

from evaluation.phase3.dataset import load_corpus
from evaluation.phase3.metrics import score_ranking, summarize


def test_real_recall_distinguishes_multiple_relevant_sources_from_hit_rate():
    m = score_ranking(["a", "x", "y"], {"a", "b"}, 3)
    assert m["recall"] == 0.5
    assert m["hit_rate"] == 1
    assert m["precision"] == pytest.approx(1 / 3)
    assert m["mrr"] == 1
    assert m["ndcg"] == pytest.approx(1 / (1 + 1 / math.log2(3)))


def test_duplicate_cannot_inflate_relevance_or_promote_later_hit():
    m = score_ranking(["x", "a", "a", "b"], {"a", "b"}, 3)
    assert m["recall"] == 0.5
    assert m["mrr"] == 0.5
    assert m["precision"] == pytest.approx(1 / 3)


def test_empty_ranking_and_bad_labels():
    assert all(v == 0 for v in score_ranking([], {"a"}, 5).values())
    with pytest.raises(ValueError):
        score_ranking(["a"], set(), 5)
    with pytest.raises(ValueError):
        score_ranking(["a"], {"a"}, 0)


def test_macro_average_and_latency_percentiles():
    rows = [
        {"metrics": {"1": score_ranking(["a"], {"a"}, 1)}, "retrieval_ms": [1, 2], "total_ms": [4, 5]},
        {"metrics": {"1": score_ranking(["x"], {"b"}, 1)}, "retrieval_ms": [3, 20], "total_ms": [6, 23]},
    ]
    result = summarize(rows, (1,))
    assert result["recall@1"] == 0.5
    assert result["mrr@1"] == 0.5
    assert result["retrieval_p50_ms"] == 2.5
    assert result["retrieval_p95_ms"] == 20
    assert result["with_embedding_p95_ms"] == 23


def test_fixture_has_multisource_questions_and_distractors():
    data, digest = load_corpus()
    assert len(digest) == 64
    assert len(data["courses"]) >= 2
    assert len(data["queries"]) >= 20
    assert all(len(course["chunks"]) > 20 for course in data["courses"])
    assert any(len(query["relevant_ids"]) > 1 for query in data["queries"])


def test_cross_course_label_rejected(tmp_path):
    data, _ = load_corpus()
    corrupt = copy.deepcopy(data)
    corrupt["queries"][0]["relevant_ids"] = [corrupt["courses"][1]["chunks"][0]["id"]]
    path = tmp_path / "invalid.json"
    path.write_text(json.dumps(corrupt))
    with pytest.raises(ValueError, match="outside query course"):
        load_corpus(path)
