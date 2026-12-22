from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

import numpy as np
import psycopg
import pytest

from app.worker.queue import (
    claim_next_job,
    compute_backoff_seconds,
    compute_idempotency_key,
    enqueue_job,
    fail_or_retry_job,
    get_queue_stats,
    heartbeat_job,
    reclaim_expired_leases,
    write_chunks_and_complete_job,
)
from app.worker.runner import NonRetryableJobError, process_claimed_job


TEST_DB_URL = os.environ.get("CAMPUSAI_LOCAL_TEST_DB_URL")
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


# --- Always-run CI-safe pure unit tests ---

def test_idempotency_key_is_deterministic_and_scoped():
    k1 = compute_idempotency_key("course-a", "lec1.pdf", b"hello")
    k2 = compute_idempotency_key("course-a", "lec1.pdf", b"hello")
    k3 = compute_idempotency_key("course-b", "lec1.pdf", b"hello")
    k4 = compute_idempotency_key("course-a", "lec1.pdf", b"world")
    assert k1 == k2
    assert k1 != k3
    assert k1 != k4


def test_backoff_with_jitter_respects_ceiling():
    assert compute_backoff_seconds(1, base_seconds=0.5, max_seconds=10.0, jitter_fn=lambda: 1.0) == 0.5
    assert compute_backoff_seconds(2, base_seconds=0.5, max_seconds=10.0, jitter_fn=lambda: 1.0) == 1.0
    assert compute_backoff_seconds(10, base_seconds=0.5, max_seconds=10.0, jitter_fn=lambda: 1.0) == 10.0
    assert compute_backoff_seconds(3, base_seconds=0.5, max_seconds=10.0, jitter_fn=lambda: 0.0) == 0.0
    assert compute_backoff_seconds(3, base_seconds=0.5, max_seconds=10.0, jitter_fn=lambda: 0.5) == 1.0


# --- Real isolated PostgreSQL 17 integration tests ---

def _apply_schema(conn: psycopg.Connection) -> None:
    with conn.cursor() as cur:
        cur.execute((SQL_DIR / "001_ai_schema.sql").read_text(encoding="utf-8"))
        cur.execute((SQL_DIR / "002_ingestion_queue.sql").read_text(encoding="utf-8"))
        cur.execute("TRUNCATE ingestion_jobs, document_chunks, documents, courses CASCADE")
    conn.commit()


def _seed_doc(conn: psycopg.Connection, course_id: str | None = None, filename: str = "doc.pdf") -> tuple[str, str]:
    user_id = str(uuid.uuid4())
    with conn.cursor() as cur:
        if course_id is None:
            cur.execute(
                "INSERT INTO courses (user_id, name) VALUES (%s, %s) RETURNING id",
                (user_id, "Test Course"),
            )
            course_id = str(cur.fetchone()[0])
        cur.execute(
            "INSERT INTO documents (course_id, filename, status) VALUES (%s, %s, 'processing') RETURNING id",
            (course_id, filename),
        )
        doc_id = str(cur.fetchone()[0])
    conn.commit()
    return course_id, doc_id


@pytest.fixture
def pg_conn():
    if not TEST_DB_URL:
        pytest.skip("CAMPUSAI_LOCAL_TEST_DB_URL not set")
    with psycopg.connect(TEST_DB_URL) as conn:
        _apply_schema(conn)
        yield conn


def test_enqueue_deduplicates_identical_payload(pg_conn):
    cid, did1 = _seed_doc(pg_conn, filename="lec1.pdf")
    _, did2 = _seed_doc(pg_conn, course_id=cid, filename="lec1.pdf")
    j1 = enqueue_job(pg_conn, did1, cid, payload_bytes=b"same-bytes", filename="lec1.pdf")
    j2 = enqueue_job(pg_conn, did2, cid, payload_bytes=b"same-bytes", filename="lec1.pdf")
    assert j1["deduplicated"] is False
    assert j2["deduplicated"] is True
    assert j1["job_id"] == j2["job_id"]


def test_concurrent_workers_claim_without_duplicates(pg_conn):
    cid, _ = _seed_doc(pg_conn)
    for i in range(20):
        _, did = _seed_doc(pg_conn, course_id=cid, filename=f"d{i}.pdf")
        enqueue_job(pg_conn, did, cid, payload_bytes=f"payload-{i}".encode(), filename=f"d{i}.pdf")

    def worker_claim(wid: str) -> list[str]:
        claimed = []
        with psycopg.connect(TEST_DB_URL) as wconn:
            while True:
                job = claim_next_job(wconn, wid, lease_seconds=10.0)
                if job is None:
                    break
                claimed.append(job["job_id"])
        return claimed

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(worker_claim, ["w1", "w2", "w3", "w4"]))

    all_ids = [jid for sub in results for jid in sub]
    assert len(all_ids) == 20
    assert len(set(all_ids)) == 20


def test_fencing_blocks_stale_worker_after_lease_expiry(pg_conn):
    cid, did = _seed_doc(pg_conn, filename="fenced.pdf")
    enqueue_job(pg_conn, did, cid, payload_bytes=b"fenced", filename="fenced.pdf")

    j_stale = claim_next_job(pg_conn, "worker-stale", lease_seconds=0.1)
    assert j_stale is not None
    time.sleep(0.18)

    rec = reclaim_expired_leases(pg_conn)
    assert rec["requeued"] == 1

    j_fresh = claim_next_job(pg_conn, "worker-fresh", lease_seconds=10.0)
    assert j_fresh is not None
    assert j_fresh["job_id"] == j_stale["job_id"]
    assert j_fresh["attempt_count"] == 2

    vec = np.zeros(384, dtype=np.float32)
    vec[0] = 1.0
    stale_ok = write_chunks_and_complete_job(
        pg_conn, j_stale["job_id"], "worker-stale", did, cid,
        [{"page_number": 1, "chunk_index": 0, "content": "STALE", "embedding": vec}],
        page_count=1,
    )
    assert stale_ok is False
    assert heartbeat_job(pg_conn, j_stale["job_id"], "worker-stale") is False

    fresh_ok = write_chunks_and_complete_job(
        pg_conn, j_fresh["job_id"], "worker-fresh", did, cid,
        [{"page_number": 1, "chunk_index": 0, "content": "FRESH", "embedding": vec}],
        page_count=1,
    )
    assert fresh_ok is True

    with pg_conn.cursor() as cur:
        cur.execute("SELECT content FROM document_chunks WHERE document_id = %s", (did,))
        rows = cur.fetchall()
    assert rows == [("FRESH",)]


def test_subprocess_sigkill_crash_recovery_zero_duplicate_chunks(pg_conn):
    cid, did = _seed_doc(pg_conn, filename="crash.pdf")
    enqueue_job(pg_conn, did, cid, payload_bytes=b"SLEEP:5.0", filename="crash.pdf", max_attempts=3)

    ai_root = str(Path(__file__).resolve().parents[1])
    p1 = subprocess.Popen(
        [
            sys.executable, "-m", "app.worker.runner",
            "--dsn", TEST_DB_URL,
            "--worker-id", "victim",
            "--concurrency", "1",
            "--lease-seconds", "0.4",
            "--mode", "synthetic",
        ],
        cwd=ai_root,
    )
    # Wait until victim claims the job
    deadline = time.time() + 5.0
    claimed = False
    while time.time() < deadline:
        with pg_conn.cursor() as cur:
            cur.execute("SELECT status, lease_owner FROM ingestion_jobs WHERE document_id = %s", (did,))
            row = cur.fetchone()
        if row and row[0] == "running" and row[1] == "victim":
            claimed = True
            break
        time.sleep(0.05)
    assert claimed, "Victim worker never claimed job"

    os.kill(p1.pid, signal.SIGKILL)
    p1.wait(timeout=5)

    # Wait for lease expiry
    time.sleep(0.55)
    # Swap payload to normal job so recovery worker finishes quickly
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE ingestion_jobs SET payload_bytes = %s WHERE document_id = %s", (b"OK", did))
    pg_conn.commit()

    p2 = subprocess.run(
        [
            sys.executable, "-m", "app.worker.runner",
            "--dsn", TEST_DB_URL,
            "--worker-id", "rescuer",
            "--concurrency", "1",
            "--lease-seconds", "10",
            "--exit-when-idle-s", "0.3",
            "--mode", "synthetic",
        ],
        cwd=ai_root,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert p2.returncode == 0, p2.stderr

    with pg_conn.cursor() as cur:
        cur.execute("SELECT status, attempt_count FROM ingestion_jobs WHERE document_id = %s", (did,))
        j_status, attempts = cur.fetchone()
        cur.execute("SELECT status FROM documents WHERE id = %s", (did,))
        d_status = cur.fetchone()[0]
        cur.execute("SELECT count(*) FROM document_chunks WHERE document_id = %s", (did,))
        chunk_count = cur.fetchone()[0]

    assert j_status == "succeeded"
    assert attempts == 2
    assert d_status == "ready"
    assert chunk_count == 2


def test_transient_retry_then_succeed_and_poison_dead_letter(pg_conn):
    cid, did_retry = _seed_doc(pg_conn, filename="retry.pdf")

    enqueue_job(pg_conn, did_retry, cid, payload_bytes=b"retry", filename="retry.pdf", max_attempts=3)

    # First job: transient failure -> pending -> backoff -> retry -> succeeded
    j1 = claim_next_job(pg_conn, "w-retry", lease_seconds=10.0)
    assert j1 is not None
    state = fail_or_retry_job(pg_conn, j1["job_id"], "w-retry", "simulated transient 40001", retryable=True, base_backoff_s=0.05)
    assert state == "pending"
    time.sleep(0.08)
    j1_again = claim_next_job(pg_conn, "w-retry", lease_seconds=10.0)
    assert j1_again is not None and j1_again["job_id"] == j1["job_id"] and j1_again["attempt_count"] == 2
    vec = np.zeros(384, dtype=np.float32)
    vec[0] = 1.0
    assert write_chunks_and_complete_job(
        pg_conn, j1_again["job_id"], "w-retry", j1_again["document_id"], cid,
        [{"page_number": 1, "chunk_index": 0, "content": "recovered", "embedding": vec}],
        page_count=1,
    ) is True

    # Second job: poison NonRetryableJobError -> dead_letter immediately
    _, did_poison = _seed_doc(pg_conn, course_id=cid, filename="poison.pdf")
    enqueue_job(pg_conn, did_poison, cid, payload_bytes=b"poison", filename="poison.pdf", max_attempts=3)
    j2 = claim_next_job(pg_conn, "w-poison", lease_seconds=10.0)
    assert j2 is not None and j2["document_id"] == did_poison
    def poison_proc(_job, _cb):
        raise NonRetryableJobError("corrupt PDF header")

    outcome = process_claimed_job(TEST_DB_URL, "w-poison", j2, poison_proc, lease_seconds=10.0)
    assert outcome == "dead_letter"

    stats = get_queue_stats(pg_conn)
    assert stats["counts"]["succeeded"] == 1
    assert stats["counts"]["dead_letter"] == 1

    with pg_conn.cursor() as cur:
        cur.execute("SELECT status FROM documents WHERE id = %s", (j2["document_id"],))
        assert cur.fetchone()[0] == "failed"
