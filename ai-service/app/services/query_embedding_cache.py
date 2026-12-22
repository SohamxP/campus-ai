"""Bounded process-local cache of authenticated query embeddings, never responses."""
from collections import OrderedDict
from hashlib import sha256
import hmac
import math
from secrets import token_bytes
from threading import Lock
from time import monotonic

from app.core_config import settings
from app.observability import count_event, stage


class QueryEmbeddingCache:
    def __init__(self, capacity=128, ttl_seconds=600, clock=monotonic):
        self.capacity = capacity
        self.ttl_seconds = ttl_seconds
        self.clock = clock
        self._secret = token_bytes(32)
        self._lock = Lock()
        self._items = OrderedDict()

    def get(self, user_id, course_id, question, embed):
        if not self.capacity or not self.ttl_seconds:
            count_event("cache_disabled")
            with stage("embedding"):
                return embed(question)
        # Provider/model/dimension changes cannot accidentally reuse old vectors.
        key = (user_id, course_id, settings.embedding_provider,
               settings.openai_embedding_model, settings.embedding_dimensions,
               hmac.new(self._secret, question.encode("utf-8"), sha256).digest())
        now = self.clock()
        with self._lock:
            existing = self._items.pop(key, None)
            if existing is not None and existing[0] > now:
                self._items[key] = existing
                count_event("cache_hit")
                return list(existing[1])
        # No lock held during provider I/O. Concurrent misses may compute twice.
        count_event("cache_miss")
        with stage("embedding"):
            result = embed(question)
        if len(result) == settings.embedding_dimensions and all(math.isfinite(v) for v in result):
            value = tuple(result)
            with self._lock:
                now = self.clock()
                for expired in [k for k, (expiry, _) in self._items.items() if expiry <= now]:
                    self._items.pop(expired, None)
                self._items[key] = (now + self.ttl_seconds, value)
                self._items.move_to_end(key)
                while len(self._items) > self.capacity:
                    self._items.popitem(last=False)
        return list(result)

    def clear(self):
        with self._lock:
            self._items.clear()


query_cache = QueryEmbeddingCache(settings.query_embedding_cache_size, settings.query_embedding_cache_ttl)
