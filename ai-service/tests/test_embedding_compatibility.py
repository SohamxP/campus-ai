from types import SimpleNamespace
from unittest.mock import Mock

from app.services import embedding_service as emb
from app.services import generation_provider as provider


def test_openai_existing_model_dimensions_and_order(monkeypatch):
    monkeypatch.setattr(emb.settings, "embedding_provider", "openai")
    monkeypatch.setattr(emb.settings, "openai_embedding_model", "text-embedding-3-small")
    monkeypatch.setattr(emb.settings, "embedding_dimensions", 384)
    api = Mock()
    api.embeddings.create.return_value = SimpleNamespace(data=[
        SimpleNamespace(index=1, embedding=[0.2]*384),
        SimpleNamespace(index=0, embedding=[0.1]*384),
    ])
    monkeypatch.setattr(emb, "_embedding_client", lambda: api)
    assert emb.create_embeddings(["first", "second"]) == [[0.1]*384, [0.2]*384]
    api.embeddings.create.assert_called_once_with(model="text-embedding-3-small", input=["first", "second"], dimensions=384)
    api.embeddings.create.reset_mock()
    api.embeddings.create.return_value = SimpleNamespace(data=[SimpleNamespace(embedding=[0.3]*384)])
    assert emb.create_embedding("query") == [0.3]*384
    api.embeddings.create.assert_called_once_with(model="text-embedding-3-small", input="query", dimensions=384)


def test_provider_contract_routes_only_to_gemini(monkeypatch):
    adapter = Mock(return_value="answer")
    monkeypatch.setattr(provider.gemini_service, "generate", adapter)
    assert provider.generate("prompt", "owner", schema={"type":"object"}, max_output_tokens=42) == "answer"
    adapter.assert_called_once_with("prompt", "owner", schema={"type":"object"}, max_output_tokens=42)
