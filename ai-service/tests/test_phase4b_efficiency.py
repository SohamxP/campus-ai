from unittest.mock import Mock
import pytest

from app.services import query_embedding_cache as cache_module
from app.services.topic_service import normalize_topics
from app.db import retrieval_repository as retrieval


@pytest.fixture
def cache(monkeypatch):
    monkeypatch.setattr(cache_module.settings, "embedding_dimensions", 2)
    return cache_module.QueryEmbeddingCache(capacity=2, ttl_seconds=10, clock=lambda: 0)


def test_cache_isolated_by_owner_course_model_and_exact_text(cache, monkeypatch):
    embed = Mock(return_value=[0.1, 0.2])
    first = cache.get("owner", "course", "BFS?", embed)
    first[0] = 9
    assert cache.get("owner", "course", "BFS?", embed) == [0.1, 0.2]
    assert embed.call_count == 1
    cache.get("other", "course", "BFS?", embed)
    cache.get("owner", "other-course", "BFS?", embed)
    assert embed.call_count == 3
    cache.get("owner", "other-course", "bfs?", embed)
    monkeypatch.setattr(cache_module.settings, "openai_embedding_model", "different-model")
    cache.get("owner", "other-course", "bfs?", embed)
    assert embed.call_count == 5
    assert len(cache._items) == 2
    assert all("BFS?" not in str(key) for key in cache._items)


def test_cache_ttl_lru_failures_and_disabled(cache):
    now = [0]
    cache.clock = lambda: now[0]
    embed = Mock(return_value=[1.0, 0.0])
    cache.get("u", "c", "a", embed)
    cache.get("u", "c", "b", embed)
    cache.get("u", "c", "a", embed)
    cache.get("u", "c", "c", embed)
    cache.get("u", "c", "b", embed)
    assert embed.call_count == 4
    now[0] = 11
    cache.get("u", "c", "b", embed)
    assert embed.call_count == 5
    failing = Mock(side_effect=ValueError("provider failed"))
    with pytest.raises(ValueError):
        cache.get("u", "c", "new", failing)
    with pytest.raises(ValueError):
        cache.get("u", "c", "new", failing)
    assert failing.call_count == 2
    cache.capacity = 0
    cache.get("u", "c", "b", embed)
    assert embed.call_count == 6


def test_first_batch_uses_consistent_topic_spelling():
    assert normalize_topics(["TCP", "tcp ", "Routing"], []) == ["TCP", "TCP", "Routing"]


@pytest.mark.parametrize("limit,compact,relaxed,expected", [
    (5, True, True, 10), (3, True, True, 10), (10, True, True, 40),
    (5, False, True, 20), (5, True, False, 20),
])
def test_production_candidate_budget(monkeypatch, limit, compact, relaxed, expected):
    import sys
    from types import SimpleNamespace
    monkeypatch.setitem(sys.modules, "app.services.reranker_service",
                        SimpleNamespace(rerank_chunks=Mock(return_value=[])))
    monkeypatch.setattr(retrieval.settings, "compact_reranking", compact)
    hybrid = Mock(return_value=[])
    monkeypatch.setattr(retrieval, "retrieve_hybrid_chunks", hybrid)
    assert retrieval.retrieve_reranked_chunks("course", "question", [0.1], limit=limit,
                                              relaxed_keyword=relaxed) == []
    assert hybrid.call_args.kwargs["limit"] == expected
