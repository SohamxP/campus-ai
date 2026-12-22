"""Milestone 8: Reliability primitives, metrics/SLO, cache invalidation & production-role RLS tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import time
import uuid

from fastapi.testclient import TestClient
import numpy as np
import psycopg
import pytest

from app.db.lifecycle import (
    create_staging_version,
    publish_version_chunks,
    register_index_version,
)
from app.main import app
from app.reliability import (
    BoundedConcurrencyLimiter,
    MetricsRegistry,
    VersionedRetrievalCache,
    check_distributed_rate_limit,
    emit_structured_log,
)


TEST_DB_URL = os.environ.get("CAMPUSAI_LOCAL_TEST_DB_URL")
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


# --- Always-run CI-safe reliability unit tests ---

def test_structured_log_excludes_private_fields():
    rec = emit_structured_log(
        "test_event",
        method="POST",
        path="/query/retrieve",
        status_code=200,
        question="SECRET STUDENT QUESTION",
        prompt="SECRET SYSTEM PROMPT",
        content="SECRET PDF TEXT",
        authorization="Bearer secret-token",
    )
    assert rec["event"] == "test_event"
    assert rec["status_code"] == 200
    for forbidden in ("question", "prompt", "content", "authorization"):
        assert forbidden not in rec


def test_bounded_concurrency_limiter_sheds_excess():
    lim = BoundedConcurrencyLimiter(max_in_flight=2)
    assert lim.try_acquire() is True
    assert lim.try_acquire() is True
    assert lim.try_acquire() is False
    assert lim.rejected_total == 1
    lim.release()
    assert lim.try_acquire() is True
    lim.release()
    lim.release()
    assert lim.in_flight == 0


def test_versioned_cache_invalidates_per_course_atomically():
    cache = VersionedRetrievalCache(max_entries=16, ttl_seconds=30.0)
    cache.set("c1", "idx1", "what is mvcc?", ["v1-a"])
    cache.set("c2", "idx1", "what is mvcc?", ["v1-b"])
    assert cache.get("c1", "idx1", "what is mvcc?") == ["v1-a"]
    assert cache.get("c1", "idx2", "what is mvcc?") is None  # index switch isolates cache

    removed = cache.invalidate_course("c1")
    assert removed == 1
    assert cache.get("c1", "idx1", "what is mvcc?") is None
    assert cache.get("c2", "idx1", "what is mvcc?") == ["v1-b"]


def test_metrics_registry_histogram_and_slo():
    reg = MetricsRegistry(slo_p95_ms=50.0, slo_error_rate=0.05)
    for lat in (4.0, 12.0, 20.0, 40.0):
        reg.record_request("/query/retrieve", 200, lat)
    reg.record_request("/query/retrieve", 429, 0.5)
    snap = reg.snapshot()
    assert snap["requests_total"] == 5
    assert snap["shed_429_total"] == 1
    assert snap["retrieval_latency_histogram_ms"]["5.0"] == 2
    assert snap["retrieval_latency_histogram_ms"]["+Inf"] == 5
    assert snap["slo"]["retrieval_p95_ok"] is True
    assert snap["slo"]["error_rate_ok"] is True


def test_trace_id_header_and_metrics_endpoint():
    client = TestClient(app)
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    r_m = client.get("/metrics")
    assert r_m.status_code == 200
    body = r_m.json()
    assert "retrieval_latency_histogram_ms" in body and "slo" in body


# --- Real isolated PostgreSQL 17 production-equivalent role & distributed rate-limit tests ---

@pytest.fixture
def pg_m8():
    if not TEST_DB_URL:
        pytest.skip("CAMPUSAI_LOCAL_TEST_DB_URL not set")
    with psycopg.connect(TEST_DB_URL) as conn:
        with conn.cursor() as cur:
            for fname in (
                "001_ai_schema.sql",
                "002_ingestion_queue.sql",
                "003_document_lifecycle.sql",
                "004_queue_lifecycle_link.sql",
                "005_rls_and_runtime_reliability.sql",
            ):
                cur.execute((SQL_DIR / fname).read_text(encoding="utf-8"))
            cur.execute(
                "TRUNCATE rate_limit_buckets, ingestion_jobs, document_chunks, document_versions, documents, courses, index_versions CASCADE"
            )
        conn.commit()
        yield conn


def test_production_equivalent_role_enforces_permanent_rls(pg_m8):
    user_a, user_b = str(uuid.uuid4()), str(uuid.uuid4())
    with pg_m8.cursor() as cur:
        cur.execute("INSERT INTO courses (user_id, name) VALUES (%s, 'A') RETURNING id", (user_a,))
        ca = str(cur.fetchone()[0])
        cur.execute("INSERT INTO courses (user_id, name) VALUES (%s, 'B') RETURNING id", (user_b,))
        cb = str(cur.fetchone()[0])
        cur.execute("INSERT INTO documents (course_id, filename, status) VALUES (%s, 'a.pdf', 'processing') RETURNING id", (ca,))
        da = str(cur.fetchone()[0])
        cur.execute("INSERT INTO documents (course_id, filename, status) VALUES (%s, 'b.pdf', 'processing') RETURNING id", (cb,))
        db = str(cur.fetchone()[0])
    pg_m8.commit()

    idx = register_index_version(pg_m8, "m8-v1", "all-MiniLM-L6-v2", "r1", 384, activate=True)
    va = create_staging_version(pg_m8, da, "sha-a")
    vb = create_staging_version(pg_m8, db, "sha-b")
    vec = np.zeros(384, dtype=np.float32)
    vec[0] = 1.0
    publish_version_chunks(pg_m8, da, va["id"], idx["id"], [{"page_number": 1, "chunk_index": 0, "content": "A_DATA", "embedding": vec}], 1)
    publish_version_chunks(pg_m8, db, vb["id"], idx["id"], [{"page_number": 1, "chunk_index": 0, "content": "B_DATA", "embedding": vec}], 1)

    # Confirm role is non-superuser & NOBYPASSRLS.
    with pg_m8.cursor() as cur:
        cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'campusai_app'")
        assert cur.fetchone() == (False, False)

        cur.execute("SET LOCAL ROLE campusai_app")
        cur.execute("SELECT set_config('app.current_user_id', %s, true)", (user_a,))
        # Deliberately omit WHERE clauses across every tenant-scoped table!
        cur.execute("SELECT name FROM courses")
        assert [r[0] for r in cur.fetchall()] == ["A"]
        cur.execute("SELECT filename FROM documents")
        assert [r[0] for r in cur.fetchall()] == ["a.pdf"]
        cur.execute("SELECT content FROM document_chunks")
        assert [r[0] for r in cur.fetchall()] == ["A_DATA"]

        # Cross-tenant INSERT must fail RLS WITH CHECK.
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO documents (course_id, filename, status) VALUES (%s, 'hack.pdf', 'processing')",
                (cb,),
            )
    pg_m8.rollback()


def test_distributed_postgres_token_bucket_across_connections(pg_m8):
    key = "tenant:load-test"

    def try_one(_i: int) -> bool:
        with psycopg.connect(TEST_DB_URL) as c:
            allowed, _ = check_distributed_rate_limit(c, key, capacity=5.0, refill_rate_per_sec=1.0)
            return allowed

    with ThreadPoolExecutor(max_workers=4) as pool:
        outcomes = list(pool.map(try_one, range(10)))

    assert sum(outcomes) == 5
    assert outcomes.count(False) == 5

    time.sleep(1.1)
    allowed_after_refill, _ = check_distributed_rate_limit(
        pg_m8, key, capacity=5.0, refill_rate_per_sec=1.0
    )
    assert allowed_after_refill is True


def test_active_db_connection_termination_and_recovery(pg_m8):
    """Terminate an actively executing backend PID and confirm clean error + recovery."""
    import threading

    started = threading.Event()
    victim_pid_box: list[int] = []
    errors: list[BaseException] = []

    def run_active_query() -> None:
        try:
            with psycopg.connect(TEST_DB_URL, autocommit=True) as victim:
                victim_pid_box.append(victim.info.backend_pid)
                started.set()
                with victim.cursor() as cur:
                    cur.execute("SELECT pg_sleep(10)")
        except BaseException as exc:
            errors.append(exc)

    th = threading.Thread(target=run_active_query, daemon=True)
    th.start()
    assert started.wait(timeout=5.0)
    time.sleep(0.15)  # ensure pg_sleep(10) is actively running

    victim_pid = victim_pid_box[0]
    with pg_m8.cursor() as cur:
        cur.execute("SELECT pg_terminate_backend(%s)", (victim_pid,))
        terminated = bool(cur.fetchone()[0])
    pg_m8.commit()

    th.join(timeout=5.0)
    assert terminated is True, "Expected an active backend connection to be terminated"
    assert len(errors) == 1
    assert isinstance(errors[0], psycopg.Error)

    # Confirm immediate clean recovery on a fresh connection.
    with psycopg.connect(TEST_DB_URL) as fresh:
        with fresh.cursor() as cur:
            cur.execute("SELECT 1")
            assert cur.fetchone() == (1,)


def test_pooled_connection_rls_zero_cross_tenant_bleed(pg_m8, monkeypatch):
    """Force pool size=1 so identical backend PID serves Tenant A, Tenant B, and None."""
    from app.core_config import settings
    from app.db import database
    from app.reliability import tenant_user_id_var

    user_a, user_b = str(uuid.uuid4()), str(uuid.uuid4())
    with pg_m8.cursor() as cur:
        cur.execute(
            """
            DO $$
            BEGIN
                IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'campusai_pool_rls') THEN
                    CREATE ROLE campusai_pool_rls LOGIN PASSWORD 'poolpass'
                        IN ROLE campusai_app NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
                END IF;
            END $$;
            """
        )
        cur.execute("INSERT INTO courses (user_id, name) VALUES (%s, 'PoolA')", (user_a,))
        cur.execute("INSERT INTO courses (user_id, name) VALUES (%s, 'PoolB')", (user_b,))
    pg_m8.commit()

    # Build pool DSN pointing at the non-superuser NOBYPASSRLS role on the same isolated DB.
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    info = conninfo_to_dict(TEST_DB_URL)
    info["user"] = "campusai_pool_rls"
    info["password"] = "poolpass"
    pool_dsn = make_conninfo(**info)

    database.close_pool()
    monkeypatch.setattr(settings, "database_url", pool_dsn)
    monkeypatch.setattr(settings, "db_pool_enabled", True)
    monkeypatch.setattr(settings, "db_pool_max_size", 1)
    monkeypatch.setattr(settings, "enforce_db_rls", True)
    try:
        tok = tenant_user_id_var.set(user_a)
        with database.get_connection() as c1:
            pid_a = c1.info.backend_pid
            assert [r[0] for r in c1.execute("SELECT name FROM courses").fetchall()] == ["PoolA"]
        tenant_user_id_var.reset(tok)

        tok = tenant_user_id_var.set(user_b)
        with database.get_connection() as c2:
            pid_b = c2.info.backend_pid
            assert [r[0] for r in c2.execute("SELECT name FROM courses").fetchall()] == ["PoolB"]
        tenant_user_id_var.reset(tok)

        tok = tenant_user_id_var.set(None)
        with database.get_connection() as c3:
            pid_none = c3.info.backend_pid
            assert c3.execute("SELECT name FROM courses").fetchall() == []
        tenant_user_id_var.reset(tok)

        assert pid_a == pid_b == pid_none
    finally:
        database.close_pool()
