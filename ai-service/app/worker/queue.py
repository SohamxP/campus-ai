"""Transactional PostgreSQL ingestion job queue using FOR UPDATE SKIP LOCKED."""

from __future__ import annotations

import hashlib
import random
from typing import Callable, Sequence

from pgvector.psycopg import register_vector
import psycopg

RETRYABLE_SQLSTATES = frozenset({"40001", "40P01", "55P03"})


def compute_idempotency_key(
    course_id: str,
    filename: str,
    payload_bytes: bytes,
) -> str:
    h = hashlib.sha256()
    h.update(str(course_id).encode("utf-8"))
    h.update(b"\x00")
    h.update(filename.encode("utf-8"))
    h.update(b"\x00")
    h.update(payload_bytes)
    return h.hexdigest()


def compute_chunk_sha256(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def compute_backoff_seconds(
    attempt: int,
    base_seconds: float = 0.5,
    max_seconds: float = 30.0,
    jitter_fn: Callable[[], float] = random.random,
) -> float:
    """Full-jitter exponential backoff capped at max_seconds."""
    exp = max(0, attempt - 1)
    ceiling = min(max_seconds, base_seconds * (2 ** exp))
    return round(ceiling * max(0.0, min(1.0, jitter_fn())), 4)


def enqueue_job(
    conn: psycopg.Connection,
    document_id: str,
    course_id: str,
    payload_bytes: bytes | None = None,
    payload_path: str | None = None,
    filename: str = "document.pdf",
    idempotency_key: str | None = None,
    max_attempts: int = 3,
) -> dict:
    """Insert a job idempotently; returns existing row if idempotency_key matches."""
    if idempotency_key is None:
        idempotency_key = compute_idempotency_key(
            course_id, filename, payload_bytes or b""
        )

    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO ingestion_jobs (
                document_id,
                course_id,
                idempotency_key,
                payload_bytes,
                payload_path,
                max_attempts
            )
            VALUES (%s, %s, %s, %s, %s, %s)
            ON CONFLICT (idempotency_key) DO NOTHING
            RETURNING id, document_id, status, attempt_count
            """,
            (
                document_id,
                course_id,
                idempotency_key,
                payload_bytes,
                payload_path,
                max_attempts,
            ),
        )
        row = cur.fetchone()
        deduplicated = False
        if row is None:
            deduplicated = True
            cur.execute(
                """
                SELECT id, document_id, status, attempt_count
                FROM ingestion_jobs
                WHERE idempotency_key = %s
                """,
                (idempotency_key,),
            )
            row = cur.fetchone()
    conn.commit()
    return {
        "job_id": str(row[0]),
        "document_id": str(row[1]),
        "status": row[2],
        "attempt_count": row[3],
        "idempotency_key": idempotency_key,
        "deduplicated": deduplicated,
    }


def reclaim_expired_leases(conn: psycopg.Connection) -> dict[str, int]:
    """Requeue expired running jobs or dead-letter them when attempts are exhausted."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestion_jobs
            SET
                status = 'pending',
                lease_owner = NULL,
                lease_expires_at = NULL,
                available_at = now(),
                progress_stage = 'lease_reclaimed',
                last_error = COALESCE(last_error, 'lease expired; reclaimed'),
                updated_at = now()
            WHERE status = 'running'
              AND lease_expires_at <= now()
              AND attempt_count < max_attempts
            """
        )
        requeued = cur.rowcount

        cur.execute(
            """
            WITH dl AS (
                UPDATE ingestion_jobs
                SET
                    status = 'dead_letter',
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    progress_stage = 'failed',
                    last_error = COALESCE(last_error, 'lease expired; max attempts exhausted'),
                    completed_at = now(),
                    updated_at = now()
                WHERE status = 'running'
                  AND lease_expires_at <= now()
                  AND attempt_count >= max_attempts
                RETURNING document_id
            )
            UPDATE documents
            SET status = 'failed'
            WHERE id IN (SELECT document_id FROM dl)
              AND status != 'ready'
            """
        )
        dead_lettered = cur.rowcount
    conn.commit()
    return {"requeued": requeued, "dead_lettered": dead_lettered}


def claim_next_job(
    conn: psycopg.Connection,
    worker_id: str,
    lease_seconds: float = 30.0,
) -> dict | None:
    """Atomically claim one pending job using FOR UPDATE SKIP LOCKED."""
    with conn.cursor() as cur:
        cur.execute(
            """
            WITH candidate AS (
                SELECT id
                FROM ingestion_jobs
                WHERE status = 'pending'
                  AND available_at <= now()
                ORDER BY available_at ASC, created_at ASC
                FOR UPDATE SKIP LOCKED
                LIMIT 1
            )
            UPDATE ingestion_jobs j
            SET
                status = 'running',
                attempt_count = j.attempt_count + 1,
                lease_owner = %s,
                lease_expires_at = now() + (%s * interval '1 second'),
                heartbeat_at = now(),
                started_at = COALESCE(j.started_at, now()),
                progress_stage = 'claimed',
                updated_at = now()
            FROM candidate c
            WHERE j.id = c.id
            RETURNING
                j.id,
                j.document_id,
                j.course_id,
                j.payload_bytes,
                j.payload_path,
                j.attempt_count,
                j.max_attempts,
                j.created_at
            """,
            (worker_id, lease_seconds),
        )
        row = cur.fetchone()
    conn.commit()
    if row is None:
        return None
    return {
        "job_id": str(row[0]),
        "document_id": str(row[1]),
        "course_id": str(row[2]),
        "payload_bytes": bytes(row[3]) if row[3] is not None else None,
        "payload_path": row[4],
        "attempt_count": row[5],
        "max_attempts": row[6],
        "created_at": row[7],
    }


def heartbeat_job(
    conn: psycopg.Connection,
    job_id: str,
    worker_id: str,
    lease_seconds: float = 30.0,
    progress_stage: str | None = None,
    progress_pct: int | None = None,
    chunks_total: int | None = None,
    chunks_written: int | None = None,
) -> bool:
    """Renew lease & optionally update progress. Returns False if lease was lost."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE ingestion_jobs
            SET
                lease_expires_at = now() + (%s * interval '1 second'),
                heartbeat_at = now(),
                progress_stage = COALESCE(%s, progress_stage),
                progress_pct = COALESCE(%s, progress_pct),
                chunks_total = COALESCE(%s, chunks_total),
                chunks_written = COALESCE(%s, chunks_written),
                updated_at = now()
            WHERE id = %s
              AND status = 'running'
              AND lease_owner = %s
            """,
            (
                lease_seconds,
                progress_stage,
                progress_pct,
                chunks_total,
                chunks_written,
                job_id,
                worker_id,
            ),
        )
        updated = cur.rowcount == 1
    conn.commit()
    return updated


def write_chunks_and_complete_job(
    conn: psycopg.Connection,
    job_id: str,
    worker_id: str,
    document_id: str,
    course_id: str,
    chunks: Sequence[dict],
    page_count: int,
) -> bool:
    """Atomically upsert chunks, mark document ready, and complete the job.

    Fenced on `(id, status='running', lease_owner)` so a stale zombie worker
    after lease expiry cannot overwrite state or duplicate chunks.
    """
    register_vector(conn)
    with conn.cursor() as cur:
        # Lock and verify ownership first before mutating document state.
        cur.execute(
            """
            SELECT 1
            FROM ingestion_jobs
            WHERE id = %s
              AND status = 'running'
              AND lease_owner = %s
            FOR UPDATE
            """,
            (job_id, worker_id),
        )
        if cur.fetchone() is None:
            conn.rollback()
            return False

        # Idempotent replace inside the same transaction prevents duplicate or stale chunks.
        cur.execute(
            "DELETE FROM document_chunks WHERE document_id = %s",
            (document_id,),
        )
        for chunk in chunks:
            cur.execute(
                """
                INSERT INTO document_chunks (
                    document_id,
                    course_id,
                    page_number,
                    chunk_index,
                    content,
                    content_sha256,
                    embedding
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (document_id, page_number, chunk_index) DO UPDATE
                SET
                    content = EXCLUDED.content,
                    content_sha256 = EXCLUDED.content_sha256,
                    embedding = EXCLUDED.embedding
                """,
                (
                    document_id,
                    course_id,
                    chunk["page_number"],
                    chunk["chunk_index"],
                    chunk["content"],
                    compute_chunk_sha256(chunk["content"]),
                    chunk.get("embedding"),
                ),
            )

        cur.execute(
            """
            UPDATE documents
            SET status = 'ready', page_count = %s
            WHERE id = %s
            """,
            (page_count, document_id),
        )
        cur.execute(
            """
            UPDATE ingestion_jobs
            SET
                status = 'succeeded',
                lease_owner = NULL,
                lease_expires_at = NULL,
                progress_stage = 'done',
                progress_pct = 100,
                chunks_total = %s,
                chunks_written = %s,
                completed_at = now(),
                updated_at = now()
            WHERE id = %s
            """,
            (len(chunks), len(chunks), job_id),
        )
    conn.commit()
    return True


def fail_or_retry_job(
    conn: psycopg.Connection,
    job_id: str,
    worker_id: str,
    error_message: str,
    retryable: bool = True,
    base_backoff_s: float = 0.5,
    max_backoff_s: float = 30.0,
) -> str:
    """Retry with jittered backoff or move poison/exhausted job to dead_letter."""
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT document_id, attempt_count, max_attempts
            FROM ingestion_jobs
            WHERE id = %s
              AND status = 'running'
              AND lease_owner = %s
            FOR UPDATE
            """,
            (job_id, worker_id),
        )
        row = cur.fetchone()
        if row is None:
            conn.rollback()
            return "lease_lost"

        document_id, attempt_count, max_attempts = row
        truncated_err = error_message[:2000]
        if retryable and attempt_count < max_attempts:
            delay_s = compute_backoff_seconds(
                attempt_count,
                base_seconds=base_backoff_s,
                max_seconds=max_backoff_s,
            )
            cur.execute(
                """
                UPDATE ingestion_jobs
                SET
                    status = 'pending',
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    available_at = now() + (%s * interval '1 second'),
                    progress_stage = 'retry_scheduled',
                    last_error = %s,
                    updated_at = now()
                WHERE id = %s
                """,
                (delay_s, truncated_err, job_id),
            )
            new_status = "pending"
        else:
            cur.execute(
                """
                UPDATE ingestion_jobs
                SET
                    status = 'dead_letter',
                    lease_owner = NULL,
                    lease_expires_at = NULL,
                    progress_stage = 'failed',
                    last_error = %s,
                    completed_at = now(),
                    updated_at = now()
                WHERE id = %s
                """,
                (truncated_err, job_id),
            )
            cur.execute(
                "UPDATE documents SET status = 'failed' WHERE id = %s AND status != 'ready'",
                (document_id,),
            )
            new_status = "dead_letter"
    conn.commit()
    return new_status


def get_queue_stats(conn: psycopg.Connection) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT status, count(*)
            FROM ingestion_jobs
            GROUP BY status
            """
        )
        counts = {row[0]: int(row[1]) for row in cur.fetchall()}
        cur.execute(
            """
            SELECT EXTRACT(EPOCH FROM (now() - min(available_at))) * 1000.0
            FROM ingestion_jobs
            WHERE status = 'pending' AND available_at <= now()
            """
        )
        lag_row = cur.fetchone()
    return {
        "counts": counts,
        "oldest_ready_lag_ms": round(float(lag_row[0]), 2) if lag_row and lag_row[0] is not None else 0.0,
    }
