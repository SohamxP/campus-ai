from app.core_config import settings


_local_model = None


def _get_local_model():
    global _local_model

    if _local_model is None:
        from sentence_transformers import SentenceTransformer

        _local_model = SentenceTransformer(
            "sentence-transformers/all-MiniLM-L6-v2"
        )

    return _local_model


def create_embedding(text: str) -> list[float]:
    if settings.embedding_provider != "local":
        raise ValueError("Local embeddings must be verified before migration; paid embeddings are disabled.")
    model = _get_local_model()

    embedding = model.encode(
        text,
        normalize_embeddings=True,
    )

    return embedding.tolist()


def create_embeddings(
    texts: list[str],
) -> list[list[float]]:
    if not texts:
        return []

    if settings.embedding_provider != "local":
        raise ValueError("Local embeddings must be verified before migration; paid embeddings are disabled.")
    model = _get_local_model()

    embeddings = model.encode(
        texts,
        normalize_embeddings=True,
        batch_size=32,
        show_progress_bar=False,
    )

    return embeddings.tolist()
