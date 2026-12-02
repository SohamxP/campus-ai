"""Subject-independent, batched quiz-topic normalization."""
import logging
import unicodedata

import numpy as np
from openai import APIError

from app.services.embedding_service import create_embeddings

logger = logging.getLogger(__name__)
# Conservative defaults, not calibrated across providers. Leave uncertain labels intact.
MIN_SIMILARITY = 0.65
MIN_MARGIN = 0.05
BATCH_SIZE = 64


def _key(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def normalize_topics(raw_topics: list[str], canonical_topics: list[str]) -> list[str]:
    """Resolve exact labels without API calls; batch unique unmatched labels and candidates.

    Scope work to one course/request, preserve unmapped topics, and never change stored
    mastery history. An optional embedding failure does not discard generated quizzes.
    """
    if not raw_topics:
        return []
    if not canonical_topics:
        # Bootstrap consistent exact labels in the first generated batch.
        discovered = {}
        return [discovered.setdefault(_key(topic), topic) for topic in raw_topics]
    canonical = {}
    for topic in canonical_topics:
        if _key(topic):
            canonical.setdefault(_key(topic), topic)
    if not canonical:
        return list(raw_topics)
    result = [canonical.get(_key(topic), topic) for topic in raw_topics]
    unmatched = {}
    for topic in raw_topics:
        key = _key(topic)
        if key and key not in canonical:
            unmatched.setdefault(key, topic)
    if not unmatched:
        return result
    candidates = list(canonical.values())
    inputs = candidates + list(unmatched.values())
    try:
        vectors = []
        for offset in range(0, len(inputs), BATCH_SIZE):
            vectors.extend(create_embeddings(inputs[offset:offset + BATCH_SIZE]))
        matrix = np.asarray(vectors, dtype=np.float32)
        if matrix.ndim != 2 or matrix.shape[0] != len(inputs) or not np.isfinite(matrix).all():
            raise ValueError("Invalid topic embedding matrix")
        norms = np.linalg.norm(matrix, axis=1)
        unit = np.divide(matrix, norms[:, None], out=np.zeros_like(matrix),
                         where=norms[:, None] > 0)
        similarities = unit[len(candidates):] @ unit[:len(candidates)].T
        resolved = {}
        for (key, raw), scores, norm in zip(unmatched.items(), similarities, norms[len(candidates):]):
            if not norm:
                continue
            valid = [i for i in range(len(candidates)) if norms[i] > 0]
            if not valid:
                continue
            ranked = sorted(valid, key=lambda i: (-float(scores[i]), i))
            best = float(scores[ranked[0]])
            runner_up = float(scores[ranked[1]]) if len(ranked) > 1 else -1.0
            if best >= MIN_SIMILARITY and best - runner_up >= MIN_MARGIN:
                resolved[key] = candidates[ranked[0]]
        return [resolved.get(_key(raw), label) for raw, label in zip(raw_topics, result)]
    except (APIError, ValueError):
        # Do not log private topics, credentials, provider response bodies or vectors.
        logger.warning("Topic normalization unavailable; retaining original labels")
        return result


def normalize_topic(raw_topic: str, canonical_topics: list[str]) -> str:
    return normalize_topics([raw_topic], canonical_topics)[0]
