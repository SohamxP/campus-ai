from unittest.mock import Mock, MagicMock
import pytest

from app.services import topic_service as topics
from app.db import retrieval_repository as retrieval


def test_exact_topics_do_not_call_provider(monkeypatch):
    embed = Mock()
    monkeypatch.setattr(topics, "create_embeddings", embed)
    assert topics.normalize_topics(["  ACID ", "tcp"], ["ACID", "TCP"]) == ["ACID", "TCP"]
    embed.assert_not_called()


def test_batched_subject_agnostic_mapping_and_uncertain_labels(monkeypatch):
    embed = Mock(return_value=[[1,0,0], [0,1,0], [1,0,0], [0,1,0], [0,0,1], [.71,.71,0]])
    monkeypatch.setattr(topics, "create_embeddings", embed)
    raw = ["Packet delivery", "Atomic operations", "Astronomy", "Mixed", "PACKET DELIVERY"]
    canonical = ["Networks", "Transactions"]
    assert topics.normalize_topics(raw, canonical) == [
        "Networks", "Transactions", "Astronomy", "Mixed", "Networks"
    ]
    embed.assert_called_once_with(canonical + raw[:4])


def test_no_canonical_or_failed_optional_mapping(monkeypatch):
    embed = Mock(side_effect=ValueError("bad embedding"))
    monkeypatch.setattr(topics, "create_embeddings", embed)
    assert topics.normalize_topics(["BFS"], []) == ["BFS"]
    embed.assert_not_called()
    assert topics.normalize_topics([" TCP ", "Other"], ["TCP"]) == ["TCP", "Other"]


def test_relaxed_query_is_parameterized_and_course_scoped(monkeypatch):
    conn = MagicMock()
    cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    cur.fetchall.return_value = []
    monkeypatch.setattr(retrieval, "get_connection", lambda: conn)
    question = "What's a B-tree? ' | :*"
    assert retrieval.retrieve_keyword_chunks("course-id", question, 5) == []
    sql, params = cur.execute.call_args.args
    assert "plainto_tsquery" in sql
    assert "dc.course_id = %s" in sql
    assert "numnode(search.query) > 0" in sql
    assert question not in sql
    assert params == (question, "course-id", 5)


def test_weighted_fusion_does_not_let_a_keyword_only_hit_displace_best_vector():
    def row(key):
        return {"chunk_id": key}
    ranked = retrieval.reciprocal_rank_fusion(
        [row("semantic"), row("both")], [row("keyword"), row("both")],
        k=10, keyword_weight=0.15, limit=3,
    )
    ids = [row["chunk_id"] for row in ranked]
    assert ids.index("semantic") < ids.index("keyword")
    assert ranked[0]["chunk_id"] == "both"
    assert {row["chunk_id"] for row in ranked} == {"semantic", "both", "keyword"}
