"""Reliability primitives: admission control, cache consistency, structured logs, metrics & SLOs."""

from __future__ import annotations

from collections import Counter
from contextvars import ContextVar
from datetime import datetime, timezone
import hashlib
import json
import logging
import math
import threading
import time
from typing import Any
import uuid

import psycopg


trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
tenant_user_id_var: ContextVar[str | None] = ContextVar("tenant_user_id", default=None)

_log = logging.getLogger("campusai.reliability")
if not _log.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(message)s"))
    _log.addHandler(_handler)
    _log.setLevel(logging.INFO)
    _log.propagate = False


def emit_structured_log(event: str, **fields: Any) -> dict[str, Any]:
    """Emit structured JSON log strictly excluding prompts, document text, and secrets."""
    forbidden = {"prompt", "content", "authorization", "token", "password", "question", "answer"}
    safe_fields = {k: v for k, v in fields.items() if k.lower() not in forbidden}
    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "event": event,
        "trace_id": trace_id_var.get() or safe_fields.pop("trace_id", ""),
        **safe_fields,
    }
    _log.info(json.dumps(record, default=str))
    return record


def new_trace_id(incoming: str | None = None) -> str:
    if incoming and 4 <= len(incoming) <= 64:
        return incoming.strip()
    return uuid.uuid4().hex


class BoundedConcurrencyLimiter:
    """Non-blocking bounded in-flight request gate that sheds excess load cleanly."""

    def __init__(self, max_in_flight: int = 32):
        self.max_in_flight = max(1, int(max_in_flight))
        self._lock = threading.Lock()
        self._in_flight = 0
        self.rejected_total = 0

    def try_acquire(self) -> bool:
        with self._lock:
            if self._in_flight >= self.max_in_flight:
                self.rejected_total += 1
                return False
            self._in_flight += 1
            return True

    def release(self) -> None:
        with self._lock:
            if self._in_flight > 0:
                self._in_flight -= 1

    @property
    def in_flight(self) -> int:
        with self._lock:
            return self._in_flight


class VersionedRetrievalCache:
    """In-memory retrieval cache keyed by tenant, index version, and course epoch."""

    def __init__(self, max_entries: int = 512, ttl_seconds: float = 60.0):
        self.max_entries = max_entries
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._entries: dict[tuple[str, str, str, int], tuple[float, Any]] = {}
        self._course_epochs: dict[str, int] = {}
        self.hits = 0
        self.misses = 0
        self.invalidations = 0

    @staticmethod
    def _query_hash(query: str) -> str:
        return hashlib.sha256(query.strip().lower().encode("utf-8")).hexdigest()[:16]

    def get(self, course_id: str, index_version_id: str, query: str) -> Any | None:
        now = time.monotonic()
        with self._lock:
            epoch = self._course_epochs.get(course_id, 0)
            key = (course_id, index_version_id, self._query_hash(query), epoch)
            item = self._entries.get(key)
            if item is None or item[0] <= now:
                if item is not None:
                    self._entries.pop(key, None)
                self.misses += 1
                return None
            self.hits += 1
            return item[1]

    def set(self, course_id: str, index_version_id: str, query: str, value: Any) -> None:
        now = time.monotonic()
        with self._lock:
            epoch = self._course_epochs.get(course_id, 0)
            key = (course_id, index_version_id, self._query_hash(query), epoch)
            if len(self._entries) >= self.max_entries:
                oldest_key = min(self._entries.items(), key=lambda kv: kv[1][0])[0]
                self._entries.pop(oldest_key, None)
            self._entries[key] = (now + self.ttl_seconds, value)

    def invalidate_course(self, course_id: str) -> int:
        """Atomically bump course epoch and purge stale entries for that tenant."""
        with self._lock:
            self._course_epochs[course_id] = self._course_epochs.get(course_id, 0) + 1
            stale = [k for k in self._entries if k[0] == course_id]
            for k in stale:
                self._entries.pop(k, None)
            self.invalidations += 1
            return len(stale)

    def sync_course_epoch(self, course_id: str, external_epoch: int) -> int:
        """Synchronize local cache epoch with shared PostgreSQL epoch across processes."""
        with self._lock:
            current = self._course_epochs.get(course_id, 0)
            if external_epoch <= current:
                return 0
            self._course_epochs[course_id] = external_epoch
            stale = [k for k in self._entries if k[0] == course_id]
            for k in stale:
                self._entries.pop(k, None)
            self.invalidations += 1
            return len(stale)


def bump_course_cache_epoch(conn: psycopg.Connection, course_id: str) -> int:
    """Atomically increment a course's shared cache epoch in PostgreSQL."""
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO course_cache_epochs (course_id, epoch, updated_at)
            VALUES (%s, 1, now())
            ON CONFLICT (course_id) DO UPDATE SET
                epoch = course_cache_epochs.epoch + 1,
                updated_at = now()
            RETURNING epoch
            """,
            (course_id,),
        )
        epoch = int(cur.fetchone()[0])
    conn.commit()
    return epoch


def get_course_cache_epoch(conn: psycopg.Connection, course_id: str) -> int:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT epoch FROM course_cache_epochs WHERE course_id = %s",
            (course_id,),
        )
        row = cur.fetchone()
    return int(row[0]) if row else 0


HISTOGRAM_BUCKETS_MS = (5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0)


class MetricsRegistry:
    """Thread-safe counters, retrieval latency histogram, and SLO evaluation."""

    def __init__(self, slo_p95_ms: float = 100.0, slo_error_rate: float = 0.01):
        self.slo_p95_ms = slo_p95_ms
        self.slo_error_rate = slo_error_rate
        self._lock = threading.Lock()
        self.requests_by_status: Counter[str] = Counter()
        self.requests_by_path: Counter[str] = Counter()
        self.retrieval_buckets: dict[str, int] = {str(b): 0 for b in HISTOGRAM_BUCKETS_MS}
        self.retrieval_buckets["+Inf"] = 0
        self._retrieval_samples: list[float] = []
        self.shed_429_total = 0

    def record_request(self, path: str, status_code: int, latency_ms: float) -> None:
        with self._lock:
            status_class = f"{status_code // 100}xx"
            self.requests_by_status[status_class] += 1
            self.requests_by_path[path] += 1
            if status_code == 429:
                self.shed_429_total += 1
            if path.startswith("/query/"):
                for b in HISTOGRAM_BUCKETS_MS:
                    if latency_ms <= b:
                        self.retrieval_buckets[str(b)] += 1
                self.retrieval_buckets["+Inf"] += 1
                self._retrieval_samples.append(latency_ms)
                if len(self._retrieval_samples) > 2000:
                    self._retrieval_samples = self._retrieval_samples[-2000:]

    def _percentile(self, ordered: list[float], pct: float) -> float:
        if not ordered:
            return 0.0
        if len(ordered) == 1:
            return round(ordered[0], 3)
        pos = (pct / 100.0) * (len(ordered) - 1)
        lo, hi = math.floor(pos), math.ceil(pos)
        if lo == hi:
            return round(ordered[lo], 3)
        return round(ordered[lo] + (pos - lo) * (ordered[hi] - ordered[lo]), 3)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            total = sum(self.requests_by_status.values())
            errors_5xx = self.requests_by_status.get("5xx", 0)
            err_rate = (errors_5xx / total) if total else 0.0
            ordered = sorted(self._retrieval_samples)
            p50 = self._percentile(ordered, 50)
            p95 = self._percentile(ordered, 95)
            p99 = self._percentile(ordered, 99)
            return {
                "requests_total": total,
                "requests_by_status": dict(self.requests_by_status),
                "shed_429_total": self.shed_429_total,
                "retrieval_latency_histogram_ms": dict(self.retrieval_buckets),
                "retrieval_latency_ms": {
                    "count": len(ordered),
                    "p50": p50,
                    "p95": p95,
                    "p99": p99,
                },
                "slo": {
                    "target_retrieval_p95_ms": self.slo_p95_ms,
                    "target_error_rate": self.slo_error_rate,
                    "actual_error_rate": round(err_rate, 6),
                    "retrieval_p95_ok": p95 <= self.slo_p95_ms if ordered else True,
                    "error_rate_ok": err_rate <= self.slo_error_rate,
                },
            }

    def reset(self) -> None:
        with self._lock:
            self.requests_by_status.clear()
            self.requests_by_path.clear()
            self.retrieval_buckets = {str(b): 0 for b in HISTOGRAM_BUCKETS_MS}
            self.retrieval_buckets["+Inf"] = 0
            self._retrieval_samples.clear()
            self.shed_429_total = 0


def check_distributed_rate_limit(
    conn: psycopg.Connection,
    bucket_key: str,
    capacity: float = 20.0,
    refill_rate_per_sec: float = 10.0,
    cost: float = 1.0,
) -> tuple[bool, float]:
    """Atomic PostgreSQL token-bucket admission control shared across API processes.

    Returns `(allowed, remaining_tokens)`.
    """
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO rate_limit_buckets (bucket_key, tokens, refilled_at)
            VALUES (%s, %s, now())
            ON CONFLICT (bucket_key) DO UPDATE SET
                tokens = LEAST(
                    %s,
                    rate_limit_buckets.tokens
                    + GREATEST(0.0, EXTRACT(EPOCH FROM (now() - rate_limit_buckets.refilled_at))) * %s
                ),
                refilled_at = now()
            RETURNING tokens
            """,
            (bucket_key, capacity, capacity, refill_rate_per_sec),
        )
        available = float(cur.fetchone()[0])
        if available >= cost:
            remaining = available - cost
            cur.execute(
                "UPDATE rate_limit_buckets SET tokens = %s WHERE bucket_key = %s",
                (remaining, bucket_key),
            )
            conn.commit()
            return True, round(remaining, 4)
    conn.commit()
    return False, round(available, 4)


metrics_registry = MetricsRegistry()
concurrency_limiter = BoundedConcurrencyLimiter(max_in_flight=32)
retrieval_cache = VersionedRetrievalCache()
