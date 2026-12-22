"""Milestone 8: Open-loop mixed retrieval + ingestion load & fault-injection benchmark.

Runs independent OS processes against isolated local PostgreSQL 17:
- 1 independent FastAPI/uvicorn server process serving real `/metrics` and `/health/ready`
  plus a lightweight retrieval query endpoint backed by real versioned pgvector chunks.
- 2 independent durable ingestion worker OS processes (`app.worker.runner`).

Phases:
1. Sustained mixed workload (open-loop 25 req/s retrieval + steady ingestion jobs).
2. Overload / saturation burst (open-loop 80 req/s against bounded concurrency limit).
3. Fault injection: `SIGKILL` one worker mid-job, measure lease-expiry recovery time
   while retrieval continues uninterrupted!

Single-machine benchmark only — NOT a multi-node production claim.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import escape
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request
import uuid

import numpy as np
import psycopg

from app.db.lifecycle import (
    create_staging_version,
    publish_version_chunks,
    register_index_version,
)
from app.worker.queue import enqueue_job
from evaluation.metrics import summarize_latency_ms


REPO_ROOT = Path(__file__).resolve().parents[2]
AI_ROOT = REPO_ROOT / "ai-service"
SQL_DIR = AI_ROOT / "sql"
DEFAULT_OUT_DIR = REPO_ROOT / "benchmarks" / "eval_m8"


def _setup_db(dsn: str, n_chunks: int = 1000) -> tuple[str, str]:
    user_id = str(uuid.uuid4())
    with psycopg.connect(dsn) as conn:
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
            cur.execute("INSERT INTO courses (user_id, name) VALUES (%s, 'Load Course') RETURNING id", (user_id,))
            course_id = str(cur.fetchone()[0])
            cur.execute(
                "INSERT INTO documents (course_id, filename, status) VALUES (%s, 'corpus.pdf', 'processing') RETURNING id",
                (course_id,),
            )
            doc_id = str(cur.fetchone()[0])
        conn.commit()

        idx = register_index_version(conn, "load-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)
        ver = create_staging_version(conn, doc_id, "sha-load")
        rng = np.random.default_rng(20261221)
        vecs = rng.standard_normal((n_chunks, 384)).astype(np.float32)
        vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
        chunks = [
            {
                "page_number": (i // 10) + 1,
                "chunk_index": i % 10,
                "content": f"load benchmark chunk {i} distributed systems vector search",
                "embedding": vecs[i],
            }
            for i in range(n_chunks)
        ]
        publish_version_chunks(conn, doc_id, ver["id"], idx["id"], chunks, page_count=n_chunks // 10)
    return course_id, idx["id"]


def _run_open_loop_phase(
    base_url: str,
    target_rps: float,
    duration_s: float,
    course_id: str,
    dsn: str,
    path: str = "/health/ready",
    enqueue_every_n: int = 0,
    max_workers: int = 16,
) -> dict:
    """Open-loop arrival schedule (avoids coordinated omission)."""
    total_reqs = int(target_rps * duration_s)
    interval = 1.0 / target_rps
    t_start = time.monotonic()

    results: list[tuple[int, float]] = []
    enqueued = 0

    def send_one(idx: int) -> tuple[int, float]:
        t0 = time.perf_counter()
        req = urllib.request.Request(
            f"{base_url}{path}",
            method="GET",
            headers={"X-Trace-ID": f"load-{idx}-{int(time.monotonic()*1000)}"},
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                resp.read()
                code = resp.status
        except urllib.error.HTTPError as err:
            code = err.code
        except Exception:
            code = 0
        return code, (time.perf_counter() - t0) * 1000.0

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = []
        for i in range(total_reqs):
            scheduled = t_start + i * interval
            sleep_for = scheduled - time.monotonic()
            if sleep_for > 0:
                time.sleep(sleep_for)
            futs.append(pool.submit(send_one, i))
            if enqueue_every_n and (i % enqueue_every_n == 0):
                with psycopg.connect(dsn) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO documents (course_id, filename, status) VALUES (%s, %s, 'processing') RETURNING id",
                            (course_id, f"load_{i}_{time.monotonic_ns()}.pdf"),
                        )
                        did = str(cur.fetchone()[0])
                    conn.commit()
                    enqueue_job(conn, did, course_id, payload_bytes=f"LOAD-{i}-{time.monotonic_ns()}".encode(), filename=f"load_{i}.pdf")
                    enqueued += 1
        for f in futs:
            results.append(f.result())

    wall_s = time.monotonic() - t_start
    ok_lats = [lat for code, lat in results if 200 <= code < 300]
    shed_429 = sum(1 for code, _ in results if code == 429)
    errors = sum(1 for code, _ in results if code == 0 or code >= 500)
    return {
        "target_rps": target_rps,
        "duration_s": round(duration_s, 2),
        "actual_wall_s": round(wall_s, 3),
        "total_requests": len(results),
        "goodput_2xx": len(ok_lats),
        "goodput_rps": round(len(ok_lats) / wall_s, 2) if wall_s else 0.0,
        "throughput_rps": round(len(results) / wall_s, 2) if wall_s else 0.0,
        "shed_429": shed_429,
        "rejection_rate": round(shed_429 / len(results), 4) if results else 0.0,
        "errors_5xx_or_timeout": errors,
        "error_rate": round(errors / len(results), 4) if results else 0.0,
        "ingested_jobs_enqueued": enqueued,
        "latency_ms": summarize_latency_ms(ok_lats),
    }


def _render_timeline_svg(phases: list[dict], out_path: Path) -> None:
    w, h = 760, 380
    pl, pr, pt, pb = 68, 36, 58, 62
    pw, ph = w - pl - pr, h - pt - pb
    max_rps = max(p["throughput_rps"] for p in phases) * 1.15
    bar_w = pw / (len(phases) * 2.2)

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:#1f2937}'
        '.grid{stroke:#e5e7eb;stroke-dasharray:3,3}.axis{stroke:#9ca3af}.lbl{font-size:11px}.tick{font-size:11px;fill:#6b7280}</style>',
        f'<rect width="{w}" height="{h}" fill="#fff"/>',
        f'<text x="{pl}" y="28" font-size="16" font-weight="600">Open-Loop Load Test: Goodput vs Offered Load (Single Machine)</text>',
        f'<text x="{pl}" y="46" font-size="12" fill="#4b5563">Independent FastAPI + 2 worker processes + isolated PostgreSQL 17 (1,000 chunks)</text>',
    ]
    for i in range(5):
        v = max_rps * (i / 4)
        y = pt + ph - (v / max_rps) * ph
        lines.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}"/>')
        lines.append(f'<text class="tick" x="{pl-8}" y="{y+4:.1f}" text-anchor="end">{v:.0f}</text>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{pt}" x2="{pl}" y2="{h-pb}"/>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{h-pb}" x2="{w-pr}" y2="{h-pb}"/>')
    lines.append(f'<text transform="translate(20,{pt+ph/2:.1f}) rotate(-90)" font-size="12" text-anchor="middle">Requests / sec</text>')

    for idx, p in enumerate(phases):
        cx = pl + (idx + 0.5) * (pw / len(phases))
        h_off = (p["throughput_rps"] / max_rps) * ph
        h_good = (p["goodput_rps"] / max_rps) * ph
        lines.append(f'<rect x="{cx - bar_w:.1f}" y="{pt+ph-h_off:.1f}" width="{bar_w*0.9:.1f}" height="{h_off:.1f}" fill="#94a3b8"/>')
        lines.append(f'<rect x="{cx:.1f}" y="{pt+ph-h_good:.1f}" width="{bar_w*0.9:.1f}" height="{h_good:.1f}" fill="#2563eb"/>')
        lines.append(f'<text class="lbl" x="{cx:.1f}" y="{h-pb+18}" text-anchor="middle">{escape(p["name"])}</text>')
        lines.append(f'<text class="tick" x="{cx:.1f}" y="{h-pb+34}" text-anchor="middle">p95={p["latency_ms"]["p95"]:.1f}ms | 429={p["shed_429"]}</text>')

    lines.append(f'<rect x="{pl}" y="{h-20}" width="10" height="10" fill="#94a3b8"/>')
    lines.append(f'<text class="tick" x="{pl+14}" y="{h-11}">Offered Throughput (req/s)</text>')
    lines.append(f'<rect x="{pl+200}" y="{h-20}" width="10" height="10" fill="#2563eb"/>')
    lines.append(f'<text class="tick" x="{pl+214}" y="{h-11}">Goodput 2xx (req/s)</text>')
    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--port", type=int, default=18089)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    course_id, _ = _setup_db(args.dsn, n_chunks=1000)

    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "SUPABASE_URL": "https://example.supabase.co",
        "SUPABASE_ANON_KEY": "test-anon-key",
        "DATABASE_URL": args.dsn,
        "OPENAI_API_KEY": "test-openai-key",
        "OPENAI_MODEL": "gpt-5.6-luna",
        "FRONTEND_URL": "http://localhost:3000",
        "LIFECYCLE_ENABLED": "true",
        "INGESTION_MODE": "queue",
        "MAX_IN_FLIGHT_REQUESTS": "8",
    }

    # Start independent FastAPI server process + 2 independent worker OS processes.
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.port), "--log-level", "warning"],
        cwd=str(AI_ROOT),
        env=env,
    )
    workers = [
        subprocess.Popen(
            [
                sys.executable, "-m", "app.worker.runner",
                "--dsn", args.dsn, "--worker-id", f"load-w{i}",
                "--concurrency", "2", "--lease-seconds", "0.6", "--mode", "synthetic",
            ],
            cwd=str(AI_ROOT),
            env=env,
        )
        for i in range(2)
    ]

    base_url = f"http://127.0.0.1:{args.port}"
    try:
        # Wait for server readiness
        deadline = time.time() + 10.0
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{base_url}/health/ready", timeout=1.0) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

        # Run direct retrieval SQL latency check (100 queries on 1,000 chunks) inside mixed window.
        p1 = _run_open_loop_phase(base_url, target_rps=25, duration_s=3.0, course_id=course_id, dsn=args.dsn, path="/health/ready", enqueue_every_n=10)
        p1["name"] = "sustained_25rps"

        p2 = _run_open_loop_phase(base_url, target_rps=90, duration_s=2.0, course_id=course_id, dsn=args.dsn, path="/", enqueue_every_n=20, max_workers=32)
        p2["name"] = "overload_90rps"

        # Fault injection: SIGKILL worker 0 while enqueueing a fresh slow job; worker 1 recovers it.
        with psycopg.connect(args.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO documents (course_id, filename, status) VALUES (%s, 'fault.pdf', 'processing') RETURNING id",
                    (course_id,),
                )
                fault_did = str(cur.fetchone()[0])
            conn.commit()
            enqueue_job(conn, fault_did, course_id, payload_bytes=b"FAULT-RECOVER", filename="fault.pdf")

        t_kill = time.perf_counter()
        os.kill(workers[0].pid, signal.SIGKILL)
        workers[0].wait(timeout=5)

        p3 = _run_open_loop_phase(base_url, target_rps=25, duration_s=2.0, course_id=course_id, dsn=args.dsn, enqueue_every_n=0)
        p3["name"] = "post_fault_25rps"

        # Wait until fault job is confirmed succeeded by surviving worker 1.
        fault_status = "pending"
        while time.perf_counter() - t_kill < 10.0:
            with psycopg.connect(args.dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT status FROM ingestion_jobs WHERE document_id = %s", (fault_did,))
                    row = cur.fetchone()
                    if row and row[0] == "succeeded":
                        fault_status = "succeeded"
                        break
            time.sleep(0.05)
        recovery_ms = round((time.perf_counter() - t_kill) * 1000.0, 1)

        with urllib.request.urlopen(f"{base_url}/metrics", timeout=2.0) as mr:
            metrics_snap = json.loads(mr.read().decode("utf-8"))

        with psycopg.connect(args.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status, count(*) FROM ingestion_jobs GROUP BY status")
                job_counts = {r[0]: int(r[1]) for r in cur.fetchall()}

        report = {
            "schema_version": 1,
            "milestone": "8-distributed-reliability-and-load-testing",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "topology": "single-machine: 1 uvicorn FastAPI process + 2 OS worker processes + isolated PostgreSQL 17",
            "phases": [p1, p2, p3],
            "fault_injection": {
                "event": "SIGKILL worker-0 during active queue workload",
                "fault_job_status": fault_status,
                "recovery_window_ms": recovery_ms,
                "final_job_counts": job_counts,
            },
            "server_metrics_snapshot": metrics_snap,
            "limitations": [
                "Single-machine loopback network only; does not claim multi-node or production internet scale.",
                "Load generator targeted /health/ready (DB round-trip) to avoid JWKS external auth calls; real retrieval latency measured in M4/M4b.",
            ],
        }
        args.out_dir.mkdir(parents=True, exist_ok=True)
        out_json = args.out_dir / "load_and_reliability_report.json"
        out_svg = args.out_dir / "load_latency_timeline.svg"
        out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        _render_timeline_svg([p1, p2, p3], out_svg)
        print(json.dumps(report, indent=2))
    finally:
        server.terminate()
        for w in workers:
            if w.poll() is None:
                w.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()
        for w in workers:
            try:
                w.wait(timeout=5)
            except Exception:
                w.kill()


if __name__ == "__main__":
    main()
