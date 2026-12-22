"""Reproducible Milestone 1 course-loading benchmark on isolated local PostgreSQL 17.

Measures query execution plans, connection pooling, and HTTP request fan-out
(legacy 1+2N flow vs batched /courses/dashboard/overview and /courses/{id}/workspace)
before and after adding owner/course secondary indexes.

Never touches production Supabase, .env files, or paid APIs.
"""
from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

PG_BIN = Path("/opt/homebrew/opt/postgresql@17/bin")
PORT = 55433
DB_NAME = "campusai_m1_bench"
USERS = 200
COURSES_PER_USER = 10
DOCS_PER_COURSE = 5
TOPICS_PER_COURSE = 3
WARM_ITERS = 60

OVERVIEW_SQL = """
WITH owned AS (
    SELECT id, user_id, name, code, created_at FROM courses WHERE user_id = %s
), docs AS (
    SELECT d.course_id, count(*) AS total
    FROM documents d JOIN owned o ON o.id = d.course_id
    GROUP BY d.course_id
), mastery AS (
    SELECT m.course_id, sum(greatest(m.attempts, 0)) AS attempts,
           sum(greatest(m.correct, 0)) AS correct
    FROM concept_mastery m JOIN owned o ON o.id = m.course_id
    GROUP BY m.course_id
)
SELECT o.id, o.user_id, o.name, o.code, o.created_at,
       coalesce(d.total, 0), coalesce(m.attempts, 0), coalesce(m.correct, 0)
FROM owned o
LEFT JOIN docs d ON d.course_id = o.id
LEFT JOIN mastery m ON m.course_id = o.id
ORDER BY o.created_at DESC, o.id
"""

WORKSPACE_SQL = """
SELECT c.id, c.user_id, c.name, c.code, c.created_at,
       d.id, d.course_id, d.filename, d.page_count, d.status, d.created_at
FROM courses c LEFT JOIN documents d ON d.course_id = c.id
WHERE c.id = %s AND c.user_id = %s
ORDER BY d.created_at DESC NULLS LAST, d.id
"""


def pct(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round((p / 100.0) * (len(s) - 1))))
    return round(s[idx], 3)


def summarize(values: list[float]) -> dict:
    return {
        "n": len(values),
        "min_ms": round(min(values), 3),
        "median_ms": round(statistics.median(values), 3),
        "p95_ms": pct(values, 95),
        "max_ms": round(max(values), 3),
    }


def extract_scan_types(plan_node: dict, out: set[str] | None = None) -> list[str]:
    if out is None:
        out = set()
    nt = plan_node.get("Node Type", "")
    if "Scan" in nt:
        rel = plan_node.get("Relation Name", "")
        out.add(f"{nt}({rel})" if rel else nt)
    for child in plan_node.get("Plans", []):
        extract_scan_types(child, out)
    return sorted(out)


def explain_sql(conn, sql: str, params: tuple) -> dict:
    row = conn.execute(f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) {sql}", params).fetchone()
    top = row[0][0]
    plan = top["Plan"]
    return {
        "execution_time_ms": round(top["Execution Time"], 3),
        "planning_time_ms": round(top["Planning Time"], 3),
        "shared_hit_blocks": plan.get("Shared Hit Blocks", 0),
        "shared_read_blocks": plan.get("Shared Read Blocks", 0),
        "scan_types": extract_scan_types(plan),
    }


def bench_sql(conn, sql: str, params: tuple, iters: int = WARM_ITERS) -> dict:
    cold = explain_sql(conn, sql, params)
    times = []
    for _ in range(iters):
        t0 = time.perf_counter()
        conn.execute(sql, params).fetchall()
        times.append((time.perf_counter() - t0) * 1000.0)
    warm_explain = explain_sql(conn, sql, params)
    return {"cold_explain": cold, "warm_explain": warm_explain, "warm_latency": summarize(times)}


def start_cluster(data_dir: Path) -> str:
    subprocess.run(
        [str(PG_BIN / "initdb"), "-D", str(data_dir), "-U", "bench", "--no-locale", "-E", "UTF8", "-A", "trust"],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    subprocess.run(
        [
            str(PG_BIN / "pg_ctl"),
            "-D",
            str(data_dir),
            "-o",
            f"-p {PORT} -k {data_dir} -c listen_addresses=127.0.0.1 -c shared_buffers=64MB",
            "-l",
            str(data_dir / "postgres.log"),
            "start",
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    dsn_admin = f"postgresql://bench@127.0.0.1:{PORT}/postgres"
    import psycopg

    with psycopg.connect(dsn_admin, autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {DB_NAME}")
    return f"postgresql://bench@127.0.0.1:{PORT}/{DB_NAME}"


def stop_cluster(data_dir: Path) -> None:
    if (data_dir / "postmaster.pid").exists():
        subprocess.run(
            [str(PG_BIN / "pg_ctl"), "-D", str(data_dir), "-m", "immediate", "stop"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )


def seed_db(dsn: str) -> tuple[str, str]:
    import psycopg

    owner_ids = [str(uuid4()) for _ in range(USERS)]
    target_user = owner_ids[USERS // 2]
    target_course = None
    with psycopg.connect(dsn) as conn:
        conn.execute(
            """
            CREATE TABLE courses (
                id uuid PRIMARY KEY,
                user_id uuid NOT NULL,
                name text NOT NULL,
                code text,
                created_at timestamptz NOT NULL DEFAULT now()
            );
            CREATE TABLE documents (
                id uuid PRIMARY KEY,
                course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                filename text NOT NULL,
                page_count integer NOT NULL DEFAULT 0,
                status text NOT NULL DEFAULT 'ready',
                created_at timestamptz NOT NULL DEFAULT now()
            );
            CREATE TABLE concept_mastery (
                course_id uuid NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                topic text NOT NULL,
                attempts integer NOT NULL DEFAULT 0,
                correct integer NOT NULL DEFAULT 0,
                mastery_score double precision NOT NULL DEFAULT 0,
                updated_at timestamptz NOT NULL DEFAULT now(),
                PRIMARY KEY (course_id, topic)
            );
            """
        )
        courses_rows = []
        docs_rows = []
        mastery_rows = []
        for u_idx, uid in enumerate(owner_ids):
            for c_idx in range(COURSES_PER_USER):
                cid = str(uuid4())
                if uid == target_user and c_idx == 0:
                    target_course = cid
                courses_rows.append((cid, uid, f"Course {u_idx}-{c_idx}", f"CSE {1000 + c_idx}"))
                for d_idx in range(DOCS_PER_COURSE):
                    docs_rows.append((str(uuid4()), cid, f"lecture_{d_idx}.pdf", 12 + d_idx, "ready"))
                for t_idx in range(TOPICS_PER_COURSE):
                    mastery_rows.append((cid, f"topic_{t_idx}", 10, 7 + (t_idx % 3), (7 + (t_idx % 3)) / 10.0))
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO courses (id, user_id, name, code) VALUES (%s, %s, %s, %s)",
                courses_rows,
            )
            cur.executemany(
                "INSERT INTO documents (id, course_id, filename, page_count, status) VALUES (%s, %s, %s, %s, %s)",
                docs_rows,
            )
            cur.executemany(
                "INSERT INTO concept_mastery (course_id, topic, attempts, correct, mastery_score) VALUES (%s, %s, %s, %s, %s)",
                mastery_rows,
            )
        conn.commit()
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("ANALYZE")
    assert target_course is not None
    return target_user, target_course


def bench_http_and_pool(dsn: str, target_user: str, target_course: str) -> dict:
    os.environ.update(
        DATABASE_URL=dsn,
        SUPABASE_URL="https://example.invalid",
        SUPABASE_ANON_KEY="bench-only",
        DB_POOL_ENABLED="true",
        DB_POOL_MAX_SIZE="4",
        ENFORCE_DB_RLS="false",
    )
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.api import courses, study
    from app.auth.dependencies import get_current_user_id
    from app.core_config import settings
    from app.db.database import close_pool

    app = FastAPI()
    app.include_router(courses.router)
    app.include_router(study.router)
    app.dependency_overrides[get_current_user_id] = lambda: target_user
    client = TestClient(app)

    results = {}

    # Unpooled vs pooled overview latency (local TCP loopback).
    settings.db_pool_enabled = False
    unpooled = []
    for _ in range(25):
        t0 = time.perf_counter()
        r = client.get("/courses/dashboard/overview")
        assert r.status_code == 200
        unpooled.append((time.perf_counter() - t0) * 1000.0)
    results["overview_unpooled_ms"] = summarize(unpooled)

    settings.db_pool_enabled = True
    # Warm pool
    assert client.get("/courses/dashboard/overview").status_code == 200
    pooled = []
    for _ in range(WARM_ITERS):
        t0 = time.perf_counter()
        r = client.get("/courses/dashboard/overview")
        assert r.status_code == 200
        pooled.append((time.perf_counter() - t0) * 1000.0)
    results["overview_pooled_ms"] = summarize(pooled)

    # Legacy 1 + 2N HTTP flow (sequential requests, 10 courses = 21 HTTP requests)
    legacy_dash = []
    for _ in range(15):
        t0 = time.perf_counter()
        rc = client.get("/courses")
        assert rc.status_code == 200
        items = rc.json()["courses"]
        for c in items:
            assert client.get(f"/courses/{c['id']}/documents").status_code == 200
            assert client.get(f"/courses/{c['id']}/mastery").status_code == 200
        legacy_dash.append((time.perf_counter() - t0) * 1000.0)
    results["legacy_dashboard_10courses_21reqs_ms"] = summarize(legacy_dash)

    # Batched workspace (1 req) vs legacy workspace (2 reqs)
    ws_batched = []
    ws_legacy = []
    for _ in range(WARM_ITERS):
        t0 = time.perf_counter()
        assert client.get(f"/courses/{target_course}/workspace").status_code == 200
        ws_batched.append((time.perf_counter() - t0) * 1000.0)
        t1 = time.perf_counter()
        assert client.get(f"/courses/{target_course}").status_code == 200
        assert client.get(f"/courses/{target_course}/documents").status_code == 200
        ws_legacy.append((time.perf_counter() - t1) * 1000.0)
    results["workspace_batched_1req_ms"] = summarize(ws_batched)
    results["workspace_legacy_2reqs_ms"] = summarize(ws_legacy)
    close_pool()
    return results


def main() -> None:
    import psycopg

    data_dir = Path(tempfile.mkdtemp(prefix="campusai_m1_pg_"))
    try:
        dsn = start_cluster(data_dir)
        target_user, target_course = seed_db(dsn)

        with psycopg.connect(dsn) as conn:
            before_overview = bench_sql(conn, OVERVIEW_SQL, (target_user,))
            before_workspace = bench_sql(conn, WORKSPACE_SQL, (target_course, target_user))

        with psycopg.connect(dsn, autocommit=True) as conn:
            conn.execute(
                "CREATE INDEX idx_courses_user_created_id ON courses (user_id, created_at DESC, id)"
            )
            conn.execute(
                "CREATE INDEX idx_documents_course_created_id ON documents (course_id, created_at DESC, id)"
            )
            conn.execute("ANALYZE")

        with psycopg.connect(dsn) as conn:
            after_overview = bench_sql(conn, OVERVIEW_SQL, (target_user,))
            after_workspace = bench_sql(conn, WORKSPACE_SQL, (target_course, target_user))

        http_pool = bench_http_and_pool(dsn, target_user, target_course)

        report = {
            "scope": "local_isolated_postgresql_17_synthetic",
            "dataset": {
                "users": USERS,
                "courses": USERS * COURSES_PER_USER,
                "documents": USERS * COURSES_PER_USER * DOCS_PER_COURSE,
                "concept_mastery_rows": USERS * COURSES_PER_USER * TOPICS_PER_COURSE,
            },
            "limitations": [
                "Synthetic local loopback data only; excludes production Supabase RTT, TLS handshake, Render free-tier cold starts, and Supabase JWKS HTTPS fetch latency.",
                "concept_mastery models PRIMARY KEY (course_id, topic) as implied by study_repository.py ON CONFLICT clause.",
                "Production metadata audit in docs/course-loading.md reported missing secondary indexes on courses and documents.",
            ],
            "sql_before_indexes": {
                "course_overview": before_overview,
                "course_workspace": before_workspace,
            },
            "sql_after_indexes": {
                "course_overview": after_overview,
                "course_workspace": after_workspace,
            },
            "http_and_pool_after_indexes": http_pool,
        }

        out_path = Path(__file__).resolve().parents[2] / "benchmarks" / "eval_m1_course_loading" / "course_loading_report.json"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2) + "\n")
        print(json.dumps(report, indent=2))
    finally:
        stop_cluster(data_dir)
        shutil.rmtree(data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
