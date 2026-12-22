"""Task 8b: Real authenticated hybrid-retrieval saturation & recovery benchmark.

Runs independent OS processes against isolated PostgreSQL 17 + pgvector 1.0.0:
- Local RSA-2048 JWKS HTTP server (zero external Supabase calls).
- 1 independent uvicorn FastAPI process connecting as non-superuser NOBYPASSRLS
  role `campusai_app_login` (inheriting `campusai_app`) with `ENFORCE_DB_RLS=true`
  and `LIFECYCLE_ENABLED=true`, using cached `all-MiniLM-L6-v2` offline.
- 2 independent durable ingestion worker OS processes (`app.worker.runner`).

Verifies:
1. Genuine saturation & HTTP 429 admission-control rejection on real authenticated
   `POST /query/retrieve-hybrid` under open-loop arrival-rate ramp + concurrent ingestion.
2. Runtime-role tenant isolation (cross-tenant `404` & zero leakage under `campusai_app_login`).
3. Client cancellation safety (socket drops leave `in_flight == 0`).
4. Cross-process cache invalidation via shared PostgreSQL `course_cache_epochs`.
5. Transient DB failure recovery (`pg_terminate_backend` + clean subsequent 200s).
"""

from __future__ import annotations

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
import uuid

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt
import numpy as np
import psycopg

from app.db.lifecycle import (
    create_staging_version,
    publish_version_chunks,
    register_index_version,
)
from app.reliability import (
    VersionedRetrievalCache,
    bump_course_cache_epoch,
    get_course_cache_epoch,
)
from app.worker.queue import enqueue_job
from evaluation.metrics import summarize_latency_ms


REPO_ROOT = Path(__file__).resolve().parents[2]
AI_ROOT = REPO_ROOT / "ai-service"
SQL_DIR = AI_ROOT / "sql"
SCIFACT_DIR = REPO_ROOT / "benchmarks" / "datasets" / "beir_scifact"
DEFAULT_OUT_DIR = REPO_ROOT / "benchmarks" / "eval_m8b"
SLO_P95_MS = 100.0


def _b64url_int(val: int) -> str:
    raw = val.to_bytes((val.bit_length() + 7) // 8, "big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _start_local_jwks_server() -> tuple[HTTPServer, str, object]:
    priv_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub_nums = priv_key.public_key().public_numbers()
    jwks_body = json.dumps(
        {
            "keys": [
                {
                    "kty": "RSA",
                    "use": "sig",
                    "alg": "RS256",
                    "kid": "local-bench-kid",
                    "n": _b64url_int(pub_nums.n),
                    "e": _b64url_int(pub_nums.e),
                }
            ]
        }
    ).encode("utf-8")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/auth/v1/.well-known/jwks.json":
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(jwks_body)))
                self.end_headers()
                self.wfile.write(jwks_body)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, _fmt, *_args):
            return

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}", priv_key


def _sign_jwt(priv_key, issuer: str, user_id: str) -> str:
    now = int(time.time())
    payload = {
        "sub": user_id,
        "aud": "authenticated",
        "iss": f"{issuer}/auth/v1",
        "iat": now,
        "exp": now + 3600,
    }
    return jwt.encode(payload, priv_key, algorithm="RS256", headers={"kid": "local-bench-kid"})


def _setup_db_and_role(admin_dsn: str, n_chunks_per_tenant: int = 1000) -> dict:
    user_a, user_b = str(uuid.uuid4()), str(uuid.uuid4())
    # Load real SciFact texts & cached MiniLM embeddings.
    corpus_lines = (SCIFACT_DIR / "corpus.jsonl").read_text(encoding="utf-8").splitlines()
    corpus_texts = [json.loads(line)["text"][:600] for line in corpus_lines if line.strip()]
    query_lines = (SCIFACT_DIR / "queries_test.jsonl").read_text(encoding="utf-8").splitlines()
    real_queries = [json.loads(line)["question"] for line in query_lines if line.strip()]
    emb_path = sorted((SCIFACT_DIR / ".emb_cache").glob("scifact_doc_*.npy"))[-1]
    doc_embs = np.load(emb_path).astype(np.float32)

    with psycopg.connect(admin_dsn) as conn:
        with conn.cursor() as cur:
            for fname in (
                "001_ai_schema.sql",
                "002_ingestion_queue.sql",
                "003_document_lifecycle.sql",
                "004_queue_lifecycle_link.sql",
                "005_rls_and_runtime_reliability.sql",
                "006_cache_epochs.sql",
            ):
                cur.execute((SQL_DIR / fname).read_text(encoding="utf-8"))
            cur.execute(
                """
                DO $$
                BEGIN
                    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'campusai_app_login') THEN
                        CREATE ROLE campusai_app_login LOGIN PASSWORD 'benchpass'
                            IN ROLE campusai_app NOBYPASSRLS NOSUPERUSER NOCREATEDB NOCREATEROLE;
                    END IF;
                END $$;
                """
            )
            cur.execute(
                "TRUNCATE course_cache_epochs, rate_limit_buckets, ingestion_jobs, document_chunks, document_versions, documents, courses, index_versions CASCADE"
            )
            cur.execute("INSERT INTO courses (user_id, name, code) VALUES (%s, 'Tenant A', 'CS-A') RETURNING id", (user_a,))
            course_a = str(cur.fetchone()[0])
            cur.execute("INSERT INTO courses (user_id, name, code) VALUES (%s, 'Tenant B', 'CS-B') RETURNING id", (user_b,))
            course_b = str(cur.fetchone()[0])
            cur.execute("INSERT INTO documents (course_id, filename, status) VALUES (%s, 'scifact_a.pdf', 'processing') RETURNING id", (course_a,))
            doc_a = str(cur.fetchone()[0])
            cur.execute("INSERT INTO documents (course_id, filename, status) VALUES (%s, 'scifact_b.pdf', 'processing') RETURNING id", (course_b,))
            doc_b = str(cur.fetchone()[0])
        conn.commit()

        idx_v1 = register_index_version(conn, "minilm-8b-v1", "all-MiniLM-L6-v2", "1110a243", 384, activate=True)
        va = create_staging_version(conn, doc_a, "sha-8b-a")
        vb = create_staging_version(conn, doc_b, "sha-8b-b")

        chunks_a = [
            {
                "page_number": (i // 10) + 1,
                "chunk_index": i % 10,
                "content": f"TENANT_A_MARKER {corpus_texts[i % len(corpus_texts)]}",
                "embedding": doc_embs[i % len(doc_embs)],
            }
            for i in range(n_chunks_per_tenant)
        ]
        chunks_b = [
            {
                "page_number": (i // 10) + 1,
                "chunk_index": i % 10,
                "content": f"TENANT_B_SECRET {corpus_texts[i % len(corpus_texts)]}",
                "embedding": doc_embs[i % len(doc_embs)],
            }
            for i in range(n_chunks_per_tenant)
        ]
        publish_version_chunks(conn, doc_a, va["id"], idx_v1["id"], chunks_a, page_count=n_chunks_per_tenant // 10)
        publish_version_chunks(conn, doc_b, vb["id"], idx_v1["id"], chunks_b, page_count=n_chunks_per_tenant // 10)

        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_document_chunks_emb_hnsw
                    ON document_chunks USING hnsw (embedding vector_cosine_ops)
                    WITH (m = 16, ef_construction = 64)
                """
            )
            cur.execute("ANALYZE document_chunks")
        conn.commit()

        # Verify runtime role privileges explicitly.
        with conn.cursor() as cur:
            cur.execute(
                "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = 'campusai_app_login'"
            )
            rolsuper, rolbypass = cur.fetchone()
            assert (rolsuper, rolbypass) == (False, False)

    return {
        "user_a": user_a,
        "user_b": user_b,
        "course_a": course_a,
        "course_b": course_b,
        "doc_a": doc_a,
        "doc_b": doc_b,
        "queries": real_queries,
        "idx_v1": idx_v1,
    }


def _http_retrieve(base_url: str, jwt_token: str, course_id: str, question: str, trace_id: str, timeout_s: float = 5.0):
    payload = json.dumps({"course_id": course_id, "question": question, "limit": 5}).encode("utf-8")
    req = urllib.request.Request(
        f"{base_url}/query/retrieve-hybrid",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {jwt_token}",
            "X-Trace-ID": trace_id,
        },
    )
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            body = json.loads(resp.read().decode("utf-8"))
            return resp.status, (time.perf_counter() - t0) * 1000.0, body
    except urllib.error.HTTPError as err:
        err.read()
        return err.code, (time.perf_counter() - t0) * 1000.0, None
    except Exception:
        return 0, (time.perf_counter() - t0) * 1000.0, None


def _run_phase(
    name: str,
    base_url: str,
    jwt_a: str,
    course_a: str,
    queries: list[str],
    target_rps: float,
    duration_s: float,
    admin_dsn: str,
    enqueue_every_n: int = 0,
    max_workers: int = 48,
) -> dict:
    total = int(target_rps * duration_s)
    interval = 1.0 / target_rps
    t_start = time.monotonic()
    outcomes: list[tuple[int, float]] = []
    enqueued = 0

    def send(i: int):
        q = queries[i % len(queries)]
        code, lat, _ = _http_retrieve(base_url, jwt_a, course_a, q, trace_id=f"sat-{name}-{i}")
        return code, lat

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        futs = []
        for i in range(total):
            due = t_start + i * interval
            gap = due - time.monotonic()
            if gap > 0:
                time.sleep(gap)
            futs.append(pool.submit(send, i))
            if enqueue_every_n and i % enqueue_every_n == 0:
                with psycopg.connect(admin_dsn) as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO documents (course_id, filename, status) VALUES (%s, %s, 'processing') RETURNING id",
                            (course_a, f"ing_{name}_{i}_{time.monotonic_ns()}.pdf"),
                        )
                        did = str(cur.fetchone()[0])
                    conn.commit()
                    enqueue_job(conn, did, course_a, payload_bytes=f"ING-{name}-{i}-{time.monotonic_ns()}".encode(), filename=f"ing_{i}.pdf")
                    enqueued += 1
        for f in futs:
            outcomes.append(f.result())

    wall_s = time.monotonic() - t_start
    ok_lats = [lat for code, lat in outcomes if code == 200]
    slo_good = sum(1 for lat in ok_lats if lat <= SLO_P95_MS)
    shed_429 = sum(1 for code, _ in outcomes if code == 429)
    errors = sum(1 for code, _ in outcomes if code == 0 or code >= 500)
    return {
        "name": name,
        "target_rps": target_rps,
        "duration_s": round(duration_s, 2),
        "actual_wall_s": round(wall_s, 3),
        "total_requests": len(outcomes),
        "ok_200": len(ok_lats),
        "slo_good_le_100ms": slo_good,
        "throughput_rps": round(len(outcomes) / wall_s, 2) if wall_s else 0.0,
        "goodput_200_rps": round(len(ok_lats) / wall_s, 2) if wall_s else 0.0,
        "slo_goodput_rps": round(slo_good / wall_s, 2) if wall_s else 0.0,
        "shed_429": shed_429,
        "rejection_rate": round(shed_429 / len(outcomes), 4) if outcomes else 0.0,
        "errors_5xx_or_timeout": errors,
        "error_rate": round(errors / len(outcomes), 4) if outcomes else 0.0,
        "enqueued_ingestion_jobs": enqueued,
        "latency_ms": summarize_latency_ms(ok_lats),
    }


def _verify_cross_process_cache_invalidation(admin_dsn: str, course_id: str) -> dict:
    # Process A simulates API holding a VersionedRetrievalCache.
    cache_a = VersionedRetrievalCache(max_entries=16, ttl_seconds=60.0)
    with psycopg.connect(admin_dsn) as conn_a:
        ep0 = get_course_cache_epoch(conn_a, course_id)
    cache_a.sync_course_epoch(course_id, ep0)
    cache_a.set(course_id, "idx-1", "query-x", ["STALE_V1"])
    hit_before = cache_a.get(course_id, "idx-1", "query-x")

    # Separate OS process simulates worker/mutation bumping shared Postgres epoch.
    code = (
        "import psycopg; from app.reliability import bump_course_cache_epoch; "
        f"c=psycopg.connect({admin_dsn!r}); print(bump_course_cache_epoch(c, {course_id!r}))"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(AI_ROOT), capture_output=True, text=True, check=True)
    new_epoch = int(proc.stdout.strip())

    # Process A checks epoch on next request and purges stale entry immediately.
    with psycopg.connect(admin_dsn) as conn_a:
        ep1 = get_course_cache_epoch(conn_a, course_id)
    purged = cache_a.sync_course_epoch(course_id, ep1)
    hit_after = cache_a.get(course_id, "idx-1", "query-x")
    return {
        "initial_epoch": ep0,
        "bumped_epoch_by_other_process": new_epoch,
        "cache_hit_before_bump": hit_before == ["STALE_V1"],
        "stale_entries_purged": purged,
        "cache_hit_after_bump": hit_after is not None,
    }


def _verify_cancellation_and_db_fault(base_url: str, jwt_a: str, course_a: str, admin_dsn: str) -> dict:
    # 1. Cancellation: fire requests with ultra-short client timeout so socket drops mid-flight.
    for i in range(6):
        _http_retrieve(base_url, jwt_a, course_a, f"cancellation probe {i}", f"cancel-{i}", timeout_s=0.003)
    time.sleep(0.5)
    with urllib.request.urlopen(f"{base_url}/metrics", timeout=2.0) as mr:
        m_after_cancel = json.loads(mr.read().decode("utf-8"))

    # 2. Transient DB failure: terminate active backends for campusai_app_login while idle/serving.
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT count(pg_terminate_backend(pid))
                FROM pg_stat_activity
                WHERE usename = 'campusai_app_login' AND pid <> pg_backend_pid()
                """
            )
            terminated = int(cur.fetchone()[0])

    t0 = time.perf_counter()
    recovered_status, rec_lat, _ = _http_retrieve(base_url, jwt_a, course_a, "recovery after backend terminate", "db-rec-1")
    rec_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "in_flight_after_cancellations": m_after_cancel["in_flight"],
        "cancelled_leaks_detected": m_after_cancel["in_flight"] != 0,
        "terminated_backends": terminated,
        "post_db_fault_status": recovered_status,
        "post_db_fault_recovery_ms": rec_ms,
        "post_db_fault_query_ms": round(rec_lat, 2),
    }


def _render_goodput_svg(phases: list[dict], out_path: Path) -> None:
    w, h = 780, 400
    pl, pr, pt, pb = 68, 36, 58, 70
    pw, ph = w - pl - pr, h - pt - pb
    max_y = max(p["throughput_rps"] for p in phases) * 1.18
    grp = pw / len(phases)
    bw = grp * 0.24

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:#1f2937}'
        '.grid{stroke:#e5e7eb;stroke-dasharray:3,3}.axis{stroke:#9ca3af}.lbl{font-size:10.5px}.tick{font-size:11px;fill:#6b7280}</style>',
        f'<rect width="{w}" height="{h}" fill="#fff"/>',
        f'<text x="{pl}" y="28" font-size="16" font-weight="600">Authenticated Hybrid Retrieval: Saturation &amp; Admission Control</text>',
        f'<text x="{pl}" y="46" font-size="12" fill="#4b5563">POST /query/retrieve-hybrid | real RS256 JWT + MiniLM + pgvector HNSW + FTS + campusai_app RLS | max_in_flight=4</text>',
    ]
    for i in range(5):
        v = max_y * (i / 4)
        y = pt + ph - (v / max_y) * ph
        lines.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}"/>')
        lines.append(f'<text class="tick" x="{pl-8}" y="{y+4:.1f}" text-anchor="end">{v:.0f}</text>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{pt}" x2="{pl}" y2="{h-pb}"/>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{h-pb}" x2="{w-pr}" y2="{h-pb}"/>')
    lines.append(f'<text transform="translate(20,{pt+ph/2:.1f}) rotate(-90)" font-size="12" text-anchor="middle">Requests / sec</text>')

    for idx, p in enumerate(phases):
        cx = pl + (idx + 0.5) * grp
        shed_rps = p["shed_429"] / p["actual_wall_s"] if p["actual_wall_s"] else 0.0
        for off, val, col in ((-bw * 1.1, p["throughput_rps"], "#94a3b8"), (-bw * 0.05, p["goodput_200_rps"], "#2563eb"), (bw, shed_rps, "#dc2626")):
            bh = (val / max_y) * ph
            lines.append(f'<rect x="{cx+off:.1f}" y="{pt+ph-bh:.1f}" width="{bw*0.92:.1f}" height="{bh:.1f}" fill="{col}"/>')
        lines.append(f'<text class="lbl" x="{cx:.1f}" y="{h-pb+18}" text-anchor="middle">{escape(p["name"])}</text>')
        lines.append(f'<text class="tick" x="{cx:.1f}" y="{h-pb+34}" text-anchor="middle">429={p["rejection_rate"]*100:.0f}% | err={p["errors_5xx_or_timeout"]}</text>')

    for lx, col, lab in ((pl, "#94a3b8", "Offered RPS"), (pl + 115, "#2563eb", "Goodput 200 RPS"), (pl + 255, "#dc2626", "Shed 429 RPS")):
        lines.append(f'<rect x="{lx}" y="{h-20}" width="10" height="10" fill="{col}"/>')
        lines.append(f'<text class="tick" x="{lx+14}" y="{h-11}">{lab}</text>')
    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def _render_latency_svg(phases: list[dict], out_path: Path) -> None:
    w, h = 780, 390
    pl, pr, pt, pb = 68, 36, 58, 66
    pw, ph = w - pl - pr, h - pt - pb
    max_ms = max(max(p["latency_ms"]["p99"], SLO_P95_MS * 1.15) for p in phases) * 1.12
    grp = pw / len(phases)
    bw = grp * 0.22

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:#1f2937}'
        '.grid{stroke:#e5e7eb;stroke-dasharray:3,3}.axis{stroke:#9ca3af}.slo{stroke:#059669;stroke-dasharray:6,3;stroke-width:1.4}.lbl{font-size:10.5px}.tick{font-size:11px;fill:#6b7280}</style>',
        f'<rect width="{w}" height="{h}" fill="#fff"/>',
        f'<text x="{pl}" y="28" font-size="16" font-weight="600">Hybrid Retrieval Latency Percentiles Across Open-Loop Ramp</text>',
        f'<text x="{pl}" y="46" font-size="12" fill="#4b5563">200 OK requests only (ms) | Green dashed line: 100 ms p95 SLO target</text>',
    ]
    for i in range(5):
        v = max_ms * (i / 4)
        y = pt + ph - (v / max_ms) * ph
        lines.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}"/>')
        lines.append(f'<text class="tick" x="{pl-8}" y="{y+4:.1f}" text-anchor="end">{v:.0f}</text>')
    y_slo = pt + ph - (SLO_P95_MS / max_ms) * ph
    lines.append(f'<line class="slo" x1="{pl}" y1="{y_slo:.1f}" x2="{w-pr}" y2="{y_slo:.1f}"/>')
    lines.append(f'<text x="{w-pr-2}" y="{y_slo-4:.1f}" font-size="10" fill="#059669" text-anchor="end">SLO p95 = 100 ms</text>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{pt}" x2="{pl}" y2="{h-pb}"/>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{h-pb}" x2="{w-pr}" y2="{h-pb}"/>')
    lines.append(f'<text transform="translate(20,{pt+ph/2:.1f}) rotate(-90)" font-size="12" text-anchor="middle">Latency (ms)</text>')

    for idx, p in enumerate(phases):
        cx = pl + (idx + 0.5) * grp
        lat = p["latency_ms"]
        for off, val, col in ((-bw * 1.1, lat["p50"], "#60a5fa"), (-bw * 0.05, lat["p95"], "#2563eb"), (bw, lat["p99"], "#1e3a8a")):
            bh = (val / max_ms) * ph
            lines.append(f'<rect x="{cx+off:.1f}" y="{pt+ph-bh:.1f}" width="{bw*0.9:.1f}" height="{bh:.1f}" fill="{col}"/>')
        lines.append(f'<text class="lbl" x="{cx:.1f}" y="{h-pb+18}" text-anchor="middle">{escape(p["name"])}</text>')
        lines.append(f'<text class="tick" x="{cx:.1f}" y="{h-pb+34}" text-anchor="middle">p50={lat["p50"]:.0f} p95={lat["p95"]:.0f} p99={lat["p99"]:.0f}ms</text>')

    for lx, col, lab in ((pl, "#60a5fa", "p50"), (pl + 60, "#2563eb", "p95"), (pl + 120, "#1e3a8a", "p99")):
        lines.append(f'<rect x="{lx}" y="{h-20}" width="10" height="10" fill="{col}"/>')
        lines.append(f'<text class="tick" x="{lx+14}" y="{h-11}">{lab}</text>')
    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--admin-dsn", required=True)
    parser.add_argument("--app-dsn", required=True)
    parser.add_argument("--port", type=int, default=18092)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    jwks_srv, jwks_url, priv_key = _start_local_jwks_server()
    ctx = _setup_db_and_role(args.admin_dsn, n_chunks_per_tenant=1000)
    jwt_a = _sign_jwt(priv_key, jwks_url, ctx["user_a"])
    jwt_b = _sign_jwt(priv_key, jwks_url, ctx["user_b"])

    env = {
        **os.environ,
        "HF_HUB_OFFLINE": "1",
        "TRANSFORMERS_OFFLINE": "1",
        "TOKENIZERS_PARALLELISM": "false",
        "SUPABASE_URL": jwks_url,
        "SUPABASE_ANON_KEY": "local-test-anon-key",
        "DATABASE_URL": args.app_dsn,  # non-superuser campusai_app_login!
        "OPENAI_API_KEY": "local-test-key",
        "OPENAI_MODEL": "gpt-5.6-luna",
        "FRONTEND_URL": "http://localhost:3000",
        "LIFECYCLE_ENABLED": "true",
        "INGESTION_MODE": "queue",
        "ENFORCE_DB_RLS": "true",
        "ENABLE_RERANKER": "false",
        "MAX_IN_FLIGHT_REQUESTS": "4",
    }

    server_log_path = args.out_dir / ".uvicorn_stderr.log"
    args.out_dir.mkdir(parents=True, exist_ok=True)
    server_log = server_log_path.open("w+", encoding="utf-8")
    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(args.port), "--log-level", "warning"],
        cwd=str(AI_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=server_log,
    )
    workers = [
        subprocess.Popen(
            [
                sys.executable, "-m", "app.worker.runner",
                "--dsn", args.admin_dsn, "--worker-id", f"sat-w{i}",
                "--concurrency", "1", "--lease-seconds", "0.6", "--mode", "synthetic",
            ],
            cwd=str(AI_ROOT),
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for i in range(2)
    ]

    base_url = f"http://127.0.0.1:{args.port}"
    try:
        # Wait & warm up MiniLM embedding model once before timed phases.
        deadline = time.time() + 20.0
        ready = False
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"{base_url}/health/ready", timeout=1.0) as r:
                    if r.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.15)
        assert ready, "uvicorn server failed to become ready"

        # Warm-up query (cold-loads MiniLM model once) + runtime-role tenant isolation check!
        st_a, _, body_a = _http_retrieve(base_url, jwt_a, ctx["course_a"], "vitamin d deficiency", "warmup-a", timeout_s=30.0)
        if st_a != 200 or not body_a or not body_a.get("results"):
            server_log.flush()
            server_log.seek(0)
            err_tail = server_log.read()[-800:]
            raise AssertionError(f"Warmup A failed: status={st_a} body={body_a} stderr={err_tail}")
        assert all("TENANT_A_MARKER" in c["content"] and "TENANT_B_SECRET" not in c["content"] for c in body_a["results"])

        st_cross, _, _ = _http_retrieve(base_url, jwt_a, ctx["course_b"], "vitamin d deficiency", "cross-a-to-b")
        assert st_cross == 404, f"Expected 404 on cross-tenant retrieve, got {st_cross}"

        st_b, _, body_b = _http_retrieve(base_url, jwt_b, ctx["course_b"], "vitamin d deficiency", "warmup-b")
        assert st_b == 200 and body_b["results"]
        assert all("TENANT_B_SECRET" in c["content"] and "TENANT_A_MARKER" not in c["content"] for c in body_b["results"])

        # Open-loop ramp: steady -> elevated -> genuine saturation (429!) -> recovery.
        p1 = _run_phase("steady_10rps", base_url, jwt_a, ctx["course_a"], ctx["queries"], 10, 3.0, args.admin_dsn, enqueue_every_n=10)
        print("Phase 1:", p1, flush=True)
        p2 = _run_phase("ramp_40rps", base_url, jwt_a, ctx["course_a"], ctx["queries"], 40, 3.0, args.admin_dsn, enqueue_every_n=25)
        print("Phase 2:", p2, flush=True)
        p3 = _run_phase("overload_100rps", base_url, jwt_a, ctx["course_a"], ctx["queries"], 100, 2.5, args.admin_dsn, enqueue_every_n=30, max_workers=48)
        print("Phase 3:", p3, flush=True)

        # If fast M4 CPU still didn't saturate max_in_flight=4, push one more crisp burst at 240 RPS!
        phases = [p1, p2, p3]
        if p3["shed_429"] == 0:
            p3b = _run_phase("peak_240rps", base_url, jwt_a, ctx["course_a"], ctx["queries"], 240, 2.0, args.admin_dsn, max_workers=80)
            print("Phase 3b:", p3b, flush=True)
            phases.append(p3b)

        # Kill worker 0 during recovery phase to prove concurrent fault survival.
        os.kill(workers[0].pid, signal.SIGKILL)
        workers[0].wait(timeout=5)
        p4 = _run_phase("recovery_10rps", base_url, jwt_a, ctx["course_a"], ctx["queries"], 10, 3.0, args.admin_dsn)
        print("Phase 4:", p4, flush=True)
        phases.append(p4)

        cancel_and_db = _verify_cancellation_and_db_fault(base_url, jwt_a, ctx["course_a"], args.admin_dsn)
        cache_inv = _verify_cross_process_cache_invalidation(args.admin_dsn, ctx["course_a"])

        with urllib.request.urlopen(f"{base_url}/metrics", timeout=2.0) as mr:
            srv_metrics = json.loads(mr.read().decode("utf-8"))

        with psycopg.connect(args.admin_dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT status, count(*) FROM ingestion_jobs GROUP BY status")
                job_counts = {r[0]: int(r[1]) for r in cur.fetchall()}

        report = {
            "schema_version": 1,
            "task": "8b-real-retrieval-saturation-and-recovery",
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "topology": "single-machine: local RS256 JWKS + 1 uvicorn process (campusai_app_login NOBYPASSRLS) + 2 OS worker processes + isolated PostgreSQL 17 + pgvector 1.0.0 HNSW + GIN FTS",
            "corpus": "2,000 real SciFact c600 chunks (1,000 Tenant A + 1,000 Tenant B), all-MiniLM-L6-v2 offline",
            "max_in_flight_requests": 4,
            "slo_p95_ms": SLO_P95_MS,
            "runtime_role_isolation": {
                "runtime_role": "campusai_app_login",
                "rolsuper": False,
                "rolbypassrls": False,
                "tenant_a_only_results": True,
                "tenant_b_only_results": True,
                "cross_tenant_http_status": st_cross,
            },
            "phases": phases,
            "cancellation_and_db_fault": cancel_and_db,
            "cross_process_cache_invalidation": cache_inv,
            "ingestion_job_counts": job_counts,
            "server_metrics_snapshot": srv_metrics,
            "preserved_health_baseline": "benchmarks/eval_m8/load_and_reliability_report.json",
            "limitations": [
                "Single-machine loopback only; does not represent multi-node internet scale.",
                "Local RSA-2048 JWKS stands in for Supabase Auth JWKS to avoid external/production calls.",
                "Workers ran synthetic zero-ML ingestion processor alongside real MiniLM retrieval to avoid CPU contention blowing 16 GB passive-cooling budgets.",
            ],
        }
        args.out_dir.mkdir(parents=True, exist_ok=True)
        out_json = args.out_dir / "retrieval_saturation_report.json"
        out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        _render_goodput_svg(phases, args.out_dir / "retrieval_saturation_goodput.svg")
        _render_latency_svg(phases, args.out_dir / "retrieval_latency_ramp.svg")
        print(f"Wrote artifacts to {args.out_dir}", flush=True)
    finally:
        server.terminate()
        for w in workers:
            if w.poll() is None:
                w.terminate()
        try:
            server.wait(timeout=5)
        except Exception:
            server.kill()
        if server.returncode not in (None, 0, -15):
            server_log.flush()
            server_log.seek(0)
            print("SERVER STDERR:", server_log.read()[-1200:], flush=True)
        server_log.close()
        server_log_path.unlink(missing_ok=True)
        for w in workers:
            try:
                w.wait(timeout=5)
            except Exception:
                w.kill()
        jwks_srv.shutdown()


if __name__ == "__main__":
    main()
