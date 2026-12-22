"""Independent ingestion worker process with bounded concurrency & heartbeats."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import signal
import threading
import time
from typing import Callable
import uuid

import psycopg

from app.worker.queue import (
    RETRYABLE_SQLSTATES,
    claim_next_job,
    fail_or_retry_job,
    heartbeat_job,
    reclaim_expired_leases,
    write_chunks_and_complete_job,
)


class NonRetryableJobError(Exception):
    """Raised for poison/malformed payloads that must go directly to dead_letter."""


def default_document_processor(job: dict, progress_cb: Callable[[str, int, int], None]) -> tuple[list[dict], int]:
    """Extract PDF pages, chunk, and embed using CampusAI services."""
    from app.services.embedding_service import create_embeddings
    from app.services.pdf_service import chunk_pdf_pages, extract_pdf_pages

    payload = job["payload_bytes"]
    if payload is None and job["payload_path"]:
        payload = Path(job["payload_path"]).read_bytes()
    if not payload:
        raise NonRetryableJobError("Empty document payload")

    progress_cb("extracting", 15, 0)
    try:
        pages = extract_pdf_pages(payload)
    except Exception as exc:
        raise NonRetryableJobError(f"Unreadable PDF: {exc}") from exc

    progress_cb("chunking", 35, 0)
    chunks = chunk_pdf_pages(pages)
    if not chunks:
        raise NonRetryableJobError("No readable text chunks extracted")

    progress_cb("embedding", 60, len(chunks))
    embeddings = create_embeddings([c["content"] for c in chunks])
    embedded = [
        {**chunk, "embedding": emb}
        for chunk, emb in zip(chunks, embeddings)
    ]
    progress_cb("writing_chunks", 90, len(embedded))
    return embedded, len(pages)


def process_claimed_job(
    dsn: str,
    worker_id: str,
    job: dict,
    processor: Callable[[dict, Callable[[str, int, int], None]], tuple[list[dict], int]],
    lease_seconds: float = 30.0,
    base_backoff_s: float = 0.25,
) -> str:
    stop_hb = threading.Event()
    interval = max(0.05, lease_seconds / 3.0)

    def hb_loop() -> None:
        with psycopg.connect(dsn) as hb_conn:
            while not stop_hb.wait(interval):
                try:
                    ok = heartbeat_job(hb_conn, job["job_id"], worker_id, lease_seconds=lease_seconds)
                    if not ok:
                        return
                except psycopg.Error:
                    return

    hb_thread = threading.Thread(target=hb_loop, daemon=True)
    hb_thread.start()

    try:
        with psycopg.connect(dsn) as conn:
            def progress_cb(stage: str, pct: int, total: int) -> None:
                heartbeat_job(
                    conn,
                    job["job_id"],
                    worker_id,
                    lease_seconds=lease_seconds,
                    progress_stage=stage,
                    progress_pct=pct,
                    chunks_total=total,
                )

            chunks, page_count = processor(job, progress_cb)
            ok = write_chunks_and_complete_job(
                conn,
                job_id=job["job_id"],
                worker_id=worker_id,
                document_id=job["document_id"],
                course_id=job["course_id"],
                chunks=chunks,
                page_count=page_count,
                document_version_id=job.get("document_version_id"),
                index_version_id=job.get("index_version_id"),
            )
            return "succeeded" if ok else "lease_lost"
    except NonRetryableJobError as exc:
        with psycopg.connect(dsn) as conn:
            return fail_or_retry_job(
                conn,
                job["job_id"],
                worker_id,
                str(exc),
                retryable=False,
            )
    except Exception as exc:
        retryable = True
        if isinstance(exc, psycopg.Error) and exc.sqlstate and exc.sqlstate not in RETRYABLE_SQLSTATES:
            retryable = False
        with psycopg.connect(dsn) as conn:
            return fail_or_retry_job(
                conn,
                job["job_id"],
                worker_id,
                f"{type(exc).__name__}: {exc}",
                retryable=retryable,
                base_backoff_s=base_backoff_s,
            )
    finally:
        stop_hb.set()
        hb_thread.join(timeout=2.0)


def run_worker_loop(
    dsn: str,
    worker_id: str | None = None,
    concurrency: int = 2,
    lease_seconds: float = 30.0,
    poll_interval_s: float = 0.05,
    exit_when_idle_s: float | None = None,
    max_jobs: int | None = None,
    processor: Callable = default_document_processor,
    base_backoff_s: float = 0.25,
) -> dict:
    wid = worker_id or f"worker-{os.getpid()}-{uuid.uuid4().hex[:6]}"
    stop_flag = threading.Event()

    def _handle_sig(_signum, _frame):
        stop_flag.set()

    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, _handle_sig)
        signal.signal(signal.SIGINT, _handle_sig)

    outcomes: dict[str, int] = {"succeeded": 0, "pending": 0, "dead_letter": 0, "lease_lost": 0}
    processed = 0
    last_work = time.monotonic()

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        in_flight = []
        with psycopg.connect(dsn) as claim_conn:
            while not stop_flag.is_set():
                # Drain completed futures
                still_running = []
                for fut in in_flight:
                    if fut.done():
                        res = fut.result()
                        outcomes[res] = outcomes.get(res, 0) + 1
                        processed += 1
                    else:
                        still_running.append(fut)
                in_flight = still_running

                if max_jobs is not None and processed + len(in_flight) >= max_jobs:
                    if not in_flight:
                        break
                    time.sleep(0.01)
                    continue

                try:
                    reclaim_expired_leases(claim_conn)
                except psycopg.Error:
                    claim_conn.rollback()

                claimed_any = False
                while len(in_flight) < concurrency and not stop_flag.is_set():
                    if max_jobs is not None and processed + len(in_flight) >= max_jobs:
                        break
                    try:
                        job = claim_next_job(claim_conn, wid, lease_seconds=lease_seconds)
                    except psycopg.Error:
                        claim_conn.rollback()
                        time.sleep(poll_interval_s)
                        break
                    if job is None:
                        break
                    claimed_any = True
                    last_work = time.monotonic()
                    in_flight.append(
                        pool.submit(
                            process_claimed_job,
                            dsn,
                            wid,
                            job,
                            processor,
                            lease_seconds,
                            base_backoff_s,
                        )
                    )

                if not claimed_any and not in_flight:
                    if exit_when_idle_s is not None and (time.monotonic() - last_work) >= exit_when_idle_s:
                        break
                    time.sleep(poll_interval_s)
                else:
                    time.sleep(0.005)

        for fut in in_flight:
            res = fut.result()
            outcomes[res] = outcomes.get(res, 0) + 1
            processed += 1

    return {"worker_id": wid, "processed": processed, "outcomes": outcomes}


def _synthetic_processor(job: dict, progress_cb: Callable[[str, int, int], None]) -> tuple[list[dict], int]:
    """Deterministic zero-ML processor used for queue scaling/fault benchmarks."""
    import numpy as np

    payload = (job["payload_bytes"] or b"").decode("utf-8", errors="ignore")
    if payload.startswith("SLEEP:"):
        time.sleep(float(payload.split(":", 1)[1]))
    elif payload.startswith("POISON:"):
        raise NonRetryableJobError(payload)
    progress_cb("chunking", 40, 2)
    vec = np.zeros(384, dtype=np.float32)
    vec[0] = 1.0
    label = payload if payload else f"synthetic for {job['document_id']}"
    chunks = [
        {"page_number": 1, "chunk_index": 0, "content": f"{label} chunk 0", "embedding": vec},
        {"page_number": 1, "chunk_index": 1, "content": f"{label} chunk 1", "embedding": vec},
    ]
    progress_cb("writing_chunks", 90, 2)
    return chunks, 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--worker-id", default=None)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--lease-seconds", type=float, default=30.0)
    parser.add_argument("--exit-when-idle-s", type=float, default=None)
    parser.add_argument("--mode", choices=("document", "synthetic"), default="document")
    args = parser.parse_args()

    proc = _synthetic_processor if args.mode == "synthetic" else default_document_processor
    summary = run_worker_loop(
        dsn=args.dsn,
        worker_id=args.worker_id,
        concurrency=args.concurrency,
        lease_seconds=args.lease_seconds,
        exit_when_idle_s=args.exit_when_idle_s,
        processor=proc,
    )
    print(summary, flush=True)


if __name__ == "__main__":
    main()
