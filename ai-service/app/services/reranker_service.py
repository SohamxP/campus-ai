from math import isfinite
from threading import Lock
from sentence_transformers import CrossEncoder

MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"

model = None
_lock = Lock()


def _model():
    global model
    if model is None:
        model = CrossEncoder(MODEL_NAME)
    return model


def rerank_chunks(
    question: str,
    chunks: list[dict],
    limit: int = 5,
) -> list[dict]:
    if not chunks:
        return []

    pairs = [
        [question, chunk["content"]]
        for chunk in chunks
    ]

    with _lock:
        scores = _model().predict(pairs)
    if len(scores) != len(chunks) or any(not isfinite(float(s)) for s in scores):
        raise ValueError("Invalid reranker output")

    reranked = []

    for chunk, score in zip(chunks, scores):
        reranked.append({
            **chunk,
            "reranker_score": float(score),
        })

    reranked.sort(
        key=lambda item: item["reranker_score"],
        reverse=True,
    )

    return reranked[:limit]
