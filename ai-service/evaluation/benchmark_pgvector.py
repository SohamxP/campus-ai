"""Milestone 4: Reproducible PostgreSQL/pgvector scaling benchmark.

Benchmarks **synthetic** clustered 384-d unit-normalized vectors (scaling
workload only — NOT semantic retrieval relevance!). Targets 10K and 100K rows
on an isolated local PostgreSQL instance, stopping safely before exhausting
16 GB unified memory (1M projection documented separately).

Measures:
- Recall@10 vs exact sequential scan (ANN approximation recall)
- Index build time (seconds)
- Table / index disk usage (MB)
- Latency p50 / p95 / p99 (ms) and throughput (QPS)
- Concurrent query throughput (4 and 8 clients)
- Tenant/course filtered queries (uniform 10% vs skewed 70% hot / 0.5% cold)
- Insert / update / delete overhead (500 rows per op on 100K)
- EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) plan summaries
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html import escape
import json
import math
from pathlib import Path
import platform
import random
import subprocess
import sys
import time

import numpy as np
from pgvector.psycopg import register_vector
import psycopg

from evaluation.metrics import summarize_latency_ms


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT_DIR = REPO_ROOT / "benchmarks" / "eval_m4"
DIM = 384
TOP_K = 10
SEED = 20261221


def generate_clustered_vectors(
    n: int,
    dim: int = DIM,
    n_clusters: int = 32,
    seed: int = SEED,
) -> tuple[np.ndarray, np.ndarray]:
    """Generate unit-normalized clustered Gaussian vectors (synthetic workload)."""
    rng = np.random.default_rng(seed)
    centers = rng.standard_normal((n_clusters, dim)).astype(np.float32)
    centers /= np.linalg.norm(centers, axis=1, keepdims=True)
    cluster_ids = rng.integers(0, n_clusters, size=n)
    noise = rng.standard_normal((n, dim)).astype(np.float32) * 0.25
    vecs = centers[cluster_ids] + noise
    vecs /= np.linalg.norm(vecs, axis=1, keepdims=True)
    return vecs.astype(np.float32), cluster_ids


def generate_skewed_courses(n: int, seed: int = SEED) -> np.ndarray:
    """Assign 10 course IDs: course 0 = 70% (hot), courses 1-8 = 29.5%, course 9 = 0.5% (cold)."""
    rng = np.random.default_rng(seed + 7)
    probs = np.array([0.70] + [0.295 / 8.0] * 8 + [0.005], dtype=np.float64)
    probs /= probs.sum()
    return rng.choice(np.arange(10, dtype=np.int32), size=n, p=probs)


def _setup_table(conn: psycopg.Connection, table: str, vectors: np.ndarray, courses: np.ndarray) -> float:
    t0 = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS {table}")
        cur.execute(
            f"""
            CREATE TABLE {table} (
                id bigint PRIMARY KEY,
                course_id integer NOT NULL,
                embedding vector({vectors.shape[1]}) NOT NULL
            )
            """
        )
        cur.execute(f"CREATE INDEX idx_{table}_course ON {table} (course_id)")
        with cur.copy(
            f"COPY {table} (id, course_id, embedding) FROM STDIN (FORMAT BINARY)"
        ) as copy:
            copy.set_types(["int8", "int4", "vector"])
            for i in range(len(vectors)):
                copy.write_row((i, int(courses[i]), vectors[i]))
        cur.execute(f"ANALYZE {table}")
    conn.commit()
    return time.perf_counter() - t0


def _table_sizes_mb(conn: psycopg.Connection, table: str, index_name: str | None = None) -> dict:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT pg_relation_size(%s), pg_total_relation_size(%s)",
            (table, table),
        )
        heap_b, total_b = cur.fetchone()
        idx_b = 0
        if index_name:
            cur.execute("SELECT pg_relation_size(%s)", (index_name,))
            idx_b = cur.fetchone()[0]
    return {
        "heap_mb": round(heap_b / (1024 * 1024), 2),
        "index_mb": round(idx_b / (1024 * 1024), 2),
        "total_mb": round(total_b / (1024 * 1024), 2),
    }


def _run_queries(
    conn: psycopg.Connection,
    table: str,
    queries: np.ndarray,
    course_filter: int | None = None,
    session_sql: list[str] | None = None,
    k: int = TOP_K,
) -> tuple[list[list[int]], dict]:
    results: list[list[int]] = []
    lats_ms: list[float] = []
    where = "WHERE course_id = %s" if course_filter is not None else ""
    sql = f"SELECT id FROM {table} {where} ORDER BY embedding <=> %s LIMIT %s"

    with conn.cursor() as cur:
        if session_sql:
            for stmt in session_sql:
                cur.execute(stmt)
        for q in queries:
            params = (course_filter, q, k) if course_filter is not None else (q, k)
            t0 = time.perf_counter()
            cur.execute(sql, params)
            rows = cur.fetchall()
            lats_ms.append((time.perf_counter() - t0) * 1000.0)
            results.append([int(r[0]) for r in rows])
    return results, summarize_latency_ms(lats_ms)


def _explain_plan(
    conn: psycopg.Connection,
    table: str,
    query_vec: np.ndarray,
    course_filter: int | None = None,
    session_sql: list[str] | None = None,
) -> dict:
    where = "WHERE course_id = %s" if course_filter is not None else ""
    sql = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT id FROM {table} {where} ORDER BY embedding <=> %s LIMIT {TOP_K}"
    with conn.cursor() as cur:
        if session_sql:
            for stmt in session_sql:
                cur.execute(stmt)
        params = (course_filter, query_vec) if course_filter is not None else (query_vec,)
        cur.execute(sql, params)
        plan_json = cur.fetchone()[0][0]
    root = plan_json["Plan"]

    def collect_scans(node: dict) -> list[dict]:
        out = []
        ntype = node.get("Node Type", "")
        if "Scan" in ntype:
            out.append(
                {
                    "node_type": ntype,
                    "index_name": node.get("Index Name"),
                    "actual_rows": node.get("Actual Rows"),
                    "rows_removed_by_filter": node.get("Rows Removed by Filter"),
                    "shared_hit_blocks": node.get("Shared Hit Blocks"),
                    "shared_read_blocks": node.get("Shared Read Blocks"),
                }
            )
        for child in node.get("Plans", []):
            out.extend(collect_scans(child))
        return out

    return {
        "execution_time_ms": round(plan_json.get("Execution Time", 0.0), 3),
        "planning_time_ms": round(plan_json.get("Planning Time", 0.0), 3),
        "scans": collect_scans(root),
    }


def _ann_recall_at_k(exact_ids: list[list[int]], approx_ids: list[list[int]], k: int = TOP_K) -> float:
    if not exact_ids:
        return 0.0
    total = 0.0
    for ex, ap in zip(exact_ids, approx_ids):
        ex_set = set(ex[:k])
        if not ex_set:
            continue
        total += len(ex_set.intersection(ap[:k])) / len(ex_set)
    return round(total / len(exact_ids), 6)


def _avg_returned(results: list[list[int]]) -> float:
    return round(sum(len(r) for r in results) / len(results), 2) if results else 0.0


def _benchmark_concurrency(
    dsn: str,
    table: str,
    queries: np.ndarray,
    session_sql: list[str],
    workers: int,
) -> dict:
    # Each worker opens its own connection and runs a slice of queries.
    chunks = np.array_split(queries, workers)

    def worker_fn(q_slice: np.ndarray) -> list[float]:
        lats = []
        with psycopg.connect(dsn, autocommit=True) as wconn:
            register_vector(wconn)
            with wconn.cursor() as cur:
                for stmt in session_sql:
                    cur.execute(stmt)
                for q in q_slice:
                    t0 = time.perf_counter()
                    cur.execute(
                        f"SELECT id FROM {table} ORDER BY embedding <=> %s LIMIT {TOP_K}",
                        (q,),
                    )
                    cur.fetchall()
                    lats.append((time.perf_counter() - t0) * 1000.0)
        return lats

    t_start = time.perf_counter()
    all_lats: list[float] = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for res in pool.map(worker_fn, chunks):
            all_lats.extend(res)
    wall_s = time.perf_counter() - t_start
    return {
        "workers": workers,
        "total_queries": len(all_lats),
        "wall_seconds": round(wall_s, 3),
        "qps": round(len(all_lats) / wall_s, 2) if wall_s > 0 else 0.0,
        "latency_ms": summarize_latency_ms(all_lats),
    }


def _benchmark_writes(
    conn: psycopg.Connection,
    table: str,
    start_id: int,
    new_vecs: np.ndarray,
) -> dict:
    n = len(new_vecs)
    with conn.cursor() as cur:
        t0 = time.perf_counter()
        for i in range(n):
            cur.execute(
                f"INSERT INTO {table} (id, course_id, embedding) VALUES (%s, %s, %s)",
                (start_id + i, i % 10, new_vecs[i]),
            )
        conn.commit()
        insert_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        for i in range(n):
            cur.execute(
                f"UPDATE {table} SET embedding = %s WHERE id = %s",
                (new_vecs[(i + 1) % n], start_id + i),
            )
        conn.commit()
        update_ms = (time.perf_counter() - t0) * 1000.0

        t0 = time.perf_counter()
        cur.execute(f"DELETE FROM {table} WHERE id >= %s", (start_id,))
        conn.commit()
        delete_ms = (time.perf_counter() - t0) * 1000.0

    return {
        "op_row_count": n,
        "insert_total_ms": round(insert_ms, 2),
        "insert_ms_per_row": round(insert_ms / n, 3),
        "update_total_ms": round(update_ms, 2),
        "update_ms_per_row": round(update_ms / n, 3),
        "delete_total_ms": round(delete_ms, 2),
    }


def _render_recall_latency_svg(points: list[dict], title: str, out_path: Path) -> None:
    width, height = 760, 430
    pad_l, pad_r, pad_t, pad_b = 72, 36, 62, 64
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    xs = [max(float(p["p95_ms"]), 0.05) for p in points]
    ys = [float(p["recall10"]) for p in points]
    lxs = [math.log10(x) for x in xs]
    min_lx = math.floor(min(lxs) - 0.15)
    max_lx = math.ceil(max(lxs) + 0.15)
    min_y = max(0.0, math.floor((min(ys) - 0.05) * 10) / 10)
    max_y = 1.02

    def sx(v: float) -> float:
        return pad_l + ((math.log10(max(v, 0.05)) - min_lx) / (max_lx - min_lx)) * plot_w

    def sy(v: float) -> float:
        return pad_t + (1.0 - (v - min_y) / (max_y - min_y)) * plot_h

    colors = {"exact": "#111827", "hnsw": "#2563eb", "ivfflat": "#d97706"}
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<style>text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:#1f2937}'
        '.grid{stroke:#e5e7eb;stroke-dasharray:3,3}.axis{stroke:#9ca3af}.lbl{font-size:10.5px}.tick{font-size:11px;fill:#6b7280}</style>',
        f'<rect width="{width}" height="{height}" fill="#fff"/>',
        f'<text x="{pad_l}" y="28" font-size="16" font-weight="600">{escape(title)}</text>',
        f'<text x="{pad_l}" y="46" font-size="12" fill="#4b5563">Synthetic 384-d unit vectors (ANN Recall@10 vs exact brute-force, NOT semantic relevance)</text>',
    ]
    for i in range(6):
        v = min_y + (max_y - min_y) * (i / 5)
        y = sy(v)
        lines.append(f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{width-pad_r}" y2="{y:.1f}"/>')
        lines.append(f'<text class="tick" x="{pad_l-8}" y="{y+4:.1f}" text-anchor="end">{v:.2f}</text>')
    for exp in range(int(min_lx), int(max_lx) + 1):
        val = 10.0 ** exp
        x = sx(val)
        if pad_l <= x <= width - pad_r:
            lines.append(f'<line class="grid" x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" y2="{height-pad_b}"/>')
            lines.append(f'<text class="tick" x="{x:.1f}" y="{height-pad_b+18}" text-anchor="middle">{val:g}</text>')
    lines.append(f'<line class="axis" x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{height-pad_b}"/>')
    lines.append(f'<line class="axis" x1="{pad_l}" y1="{height-pad_b}" x2="{width-pad_r}" y2="{height-pad_b}"/>')
    lines.append(f'<text x="{pad_l+plot_w/2:.1f}" y="{height-18}" font-size="12" text-anchor="middle">Query Latency p95 (ms, log scale — lower is better)</text>')
    lines.append(f'<text transform="translate(20,{pad_t+plot_h/2:.1f}) rotate(-90)" font-size="12" text-anchor="middle">ANN Recall@10 vs Exact</text>')

    for idx, p in enumerate(points):
        x, y = sx(p["p95_ms"]), sy(p["recall10"])
        col = colors.get(p["family"], "#6b7280")
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="5.5" fill="{col}"/>')
        anchor = "end" if x > width - pad_r - 130 else "start"
        dx = -8 if anchor == "end" else 8
        dy = -7 if idx % 2 == 0 else 13
        lines.append(f'<text class="lbl" x="{x+dx:.1f}" y="{y+dy:.1f}" text-anchor="{anchor}">{escape(p["label"])}</text>')

    lx_pos = pad_l
    for fam, col in colors.items():
        lines.append(f'<circle cx="{lx_pos+6}" cy="{height-38}" r="4.5" fill="{col}"/>')
        lines.append(f'<text class="tick" x="{lx_pos+15}" y="{height-34}">{fam.upper()}</text>')
        lx_pos += 90
    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def benchmark_scale(dsn: str, scale: int, n_queries: int = 100) -> dict:
    print(f"[M4] === Scale N={scale:,} ===", flush=True)
    vecs, _ = generate_clustered_vectors(scale + n_queries + 300, DIM, seed=SEED + scale)
    data_vecs = vecs[:scale]
    query_vecs = vecs[scale : scale + n_queries]
    write_vecs = vecs[scale + n_queries :]
    courses = generate_skewed_courses(scale, seed=SEED + scale)
    table = f"vec_bench_{scale}"
    lists = max(10, round(math.sqrt(scale)))

    with psycopg.connect(dsn, autocommit=True) as conn:
        register_vector(conn)
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cur.execute("SHOW server_version")
            pg_ver = cur.fetchone()[0]
            cur.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
            pgv_ver = cur.fetchone()[0]

        load_s = _setup_table(conn, table, data_vecs, courses)
        base_sizes = _table_sizes_mb(conn, table)
        print(f"  Loaded {scale:,} rows in {load_s:.2f}s (table={base_sizes['total_mb']} MB)", flush=True)

        # 1. Exact sequential scan baseline
        exact_sql = ["SET enable_indexscan = off", "SET enable_bitmapscan = off"]
        ex_ids, ex_lat = _run_queries(conn, table, query_vecs, session_sql=exact_sql)
        ex_hot_ids, ex_hot_lat = _run_queries(conn, table, query_vecs[:50], course_filter=0, session_sql=exact_sql)
        ex_cold_ids, ex_cold_lat = _run_queries(conn, table, query_vecs[:50], course_filter=9, session_sql=exact_sql)
        ex_explain = _explain_plan(conn, table, query_vecs[0], session_sql=exact_sql)
        exact_writes = _benchmark_writes(conn, table, scale, write_vecs) if scale >= 10000 else None

        scale_res = {
            "scale": scale,
            "dim": DIM,
            "postgres_version": pg_ver,
            "pgvector_version": pgv_ver,
            "load_seconds": round(load_s, 3),
            "base_sizes_mb": base_sizes,
            "configs": [
                {
                    "family": "exact",
                    "label": "exact_seq",
                    "build_seconds": 0.0,
                    "sizes_mb": base_sizes,
                    "recall10_vs_exact": 1.0,
                    "unfiltered_latency_ms": ex_lat,
                    "qps_1client": round(1000.0 / (ex_lat["mean"] or 0.001), 2),
                    "hot_course0_70pct": {
                        "recall10": 1.0,
                        "avg_returned": _avg_returned(ex_hot_ids),
                        "latency_ms": ex_hot_lat,
                    },
                    "cold_course9_0_5pct": {
                        "recall10": 1.0,
                        "avg_returned": _avg_returned(ex_cold_ids),
                        "latency_ms": ex_cold_lat,
                    },
                    "explain_unfiltered": ex_explain,
                    "writes": exact_writes,
                }
            ],
            "concurrency": {},
        }

        # 2. IVFFlat (lists = sqrt(N))
        ivf_idx = f"idx_{table}_ivfflat"
        with conn.cursor() as cur:
            cur.execute("RESET enable_indexscan; RESET enable_bitmapscan;")
            t0 = time.perf_counter()
            cur.execute(
                f"CREATE INDEX {ivf_idx} ON {table} USING ivfflat (embedding vector_cosine_ops) WITH (lists = {lists})"
            )
            ivf_build_s = time.perf_counter() - t0
            cur.execute(f"ANALYZE {table}")
        ivf_sizes = _table_sizes_mb(conn, table, ivf_idx)
        print(f"  IVFFlat (lists={lists}) built in {ivf_build_s:.2f}s (idx={ivf_sizes['index_mb']} MB)", flush=True)

        for probes in (1, 5, 10, 20):
            ssql = [
                "SET enable_seqscan = off",
                f"SET ivfflat.probes = {probes}",
            ]
            ids, lat = _run_queries(conn, table, query_vecs, session_sql=ssql)
            hot_ids, hot_lat = _run_queries(conn, table, query_vecs[:50], course_filter=0, session_sql=ssql)
            cold_ids, cold_lat = _run_queries(conn, table, query_vecs[:50], course_filter=9, session_sql=ssql)
            rec = _ann_recall_at_k(ex_ids, ids)
            scale_res["configs"].append(
                {
                    "family": "ivfflat",
                    "label": f"ivfflat_p{probes}",
                    "lists": lists,
                    "probes": probes,
                    "build_seconds": round(ivf_build_s, 3),
                    "sizes_mb": ivf_sizes,
                    "recall10_vs_exact": rec,
                    "unfiltered_latency_ms": lat,
                    "qps_1client": round(1000.0 / (lat["mean"] or 0.001), 2),
                    "hot_course0_70pct": {
                        "recall10": _ann_recall_at_k(ex_hot_ids, hot_ids),
                        "avg_returned": _avg_returned(hot_ids),
                        "latency_ms": hot_lat,
                    },
                    "cold_course9_0_5pct": {
                        "recall10": _ann_recall_at_k(ex_cold_ids, cold_ids),
                        "avg_returned": _avg_returned(cold_ids),
                        "latency_ms": cold_lat,
                    },
                    "explain_unfiltered": _explain_plan(conn, table, query_vecs[0], session_sql=ssql)
                    if probes == 10
                    else None,
                    "explain_cold_filter": _explain_plan(
                        conn, table, query_vecs[0], course_filter=9, session_sql=ssql
                    )
                    if probes == 10
                    else None,
                }
            )
        ivf_writes = _benchmark_writes(conn, table, scale, write_vecs)
        for cfg in scale_res["configs"]:
            if cfg["family"] == "ivfflat" and cfg.get("probes") == 10:
                cfg["writes"] = ivf_writes

        if scale == 100000:
            scale_res["concurrency"]["ivfflat_p10_w4"] = _benchmark_concurrency(
                dsn, table, query_vecs, ["SET enable_seqscan = off", "SET ivfflat.probes = 10"], 4
            )
            scale_res["concurrency"]["ivfflat_p10_w8"] = _benchmark_concurrency(
                dsn, table, query_vecs, ["SET enable_seqscan = off", "SET ivfflat.probes = 10"], 8
            )

        with conn.cursor() as cur:
            cur.execute(f"DROP INDEX {ivf_idx}")

        # 3. HNSW (m=16, ef_construction=64)
        hnsw_idx = f"idx_{table}_hnsw"
        with conn.cursor() as cur:
            cur.execute("SET maintenance_work_mem = '1GB'")
            t0 = time.perf_counter()
            cur.execute(
                f"CREATE INDEX {hnsw_idx} ON {table} USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)"
            )
            hnsw_build_s = time.perf_counter() - t0
            cur.execute(f"ANALYZE {table}")
        hnsw_sizes = _table_sizes_mb(conn, table, hnsw_idx)
        print(f"  HNSW (m=16, efc=64) built in {hnsw_build_s:.2f}s (idx={hnsw_sizes['index_mb']} MB)", flush=True)

        for ef_s in (10, 40, 100):
            ssql = [
                "SET enable_seqscan = off",
                f"SET hnsw.ef_search = {ef_s}",
            ]
            ids, lat = _run_queries(conn, table, query_vecs, session_sql=ssql)
            hot_ids, hot_lat = _run_queries(conn, table, query_vecs[:50], course_filter=0, session_sql=ssql)
            cold_ids, cold_lat = _run_queries(conn, table, query_vecs[:50], course_filter=9, session_sql=ssql)
            rec = _ann_recall_at_k(ex_ids, ids)
            scale_res["configs"].append(
                {
                    "family": "hnsw",
                    "label": f"hnsw_ef{ef_s}",
                    "m": 16,
                    "ef_construction": 64,
                    "ef_search": ef_s,
                    "build_seconds": round(hnsw_build_s, 3),
                    "sizes_mb": hnsw_sizes,
                    "recall10_vs_exact": rec,
                    "unfiltered_latency_ms": lat,
                    "qps_1client": round(1000.0 / (lat["mean"] or 0.001), 2),
                    "hot_course0_70pct": {
                        "recall10": _ann_recall_at_k(ex_hot_ids, hot_ids),
                        "avg_returned": _avg_returned(hot_ids),
                        "latency_ms": hot_lat,
                    },
                    "cold_course9_0_5pct": {
                        "recall10": _ann_recall_at_k(ex_cold_ids, cold_ids),
                        "avg_returned": _avg_returned(cold_ids),
                        "latency_ms": cold_lat,
                    },
                    "explain_unfiltered": _explain_plan(conn, table, query_vecs[0], session_sql=ssql)
                    if ef_s == 40
                    else None,
                    "explain_cold_filter": _explain_plan(
                        conn, table, query_vecs[0], course_filter=9, session_sql=ssql
                    )
                    if ef_s == 40
                    else None,
                }
            )
        # Also test HNSW iterative scan on cold filtered queries (pgvector >= 0.8 / 1.0)
        iter_sql = [
            "SET enable_seqscan = off",
            "SET hnsw.ef_search = 40",
            "SET hnsw.iterative_scan = relaxed_order",
        ]
        try:
            iter_cold_ids, iter_cold_lat = _run_queries(
                conn, table, query_vecs[:50], course_filter=9, session_sql=iter_sql
            )
            scale_res["hnsw_iterative_scan_cold_course9"] = {
                "recall10": _ann_recall_at_k(ex_cold_ids, iter_cold_ids),
                "avg_returned": _avg_returned(iter_cold_ids),
                "latency_ms": iter_cold_lat,
            }
        except Exception as exc:
            scale_res["hnsw_iterative_scan_cold_course9"] = {"error": str(exc)}

        hnsw_writes = _benchmark_writes(conn, table, scale, write_vecs)
        for cfg in scale_res["configs"]:
            if cfg["family"] == "hnsw" and cfg.get("ef_search") == 40:
                cfg["writes"] = hnsw_writes

        if scale == 100000:
            scale_res["concurrency"]["hnsw_ef40_w4"] = _benchmark_concurrency(
                dsn, table, query_vecs, ["SET enable_seqscan = off", "SET hnsw.ef_search = 40"], 4
            )
            scale_res["concurrency"]["hnsw_ef40_w8"] = _benchmark_concurrency(
                dsn, table, query_vecs, ["SET enable_seqscan = off", "SET hnsw.ef_search = 40"], 8
            )

        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {table}")

    return scale_res


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", required=True, help="Local isolated PostgreSQL DSN")
    parser.add_argument("--scales", nargs="+", type=int, default=[10000, 100000])
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    results = []
    for s in args.scales:
        results.append(benchmark_scale(args.dsn, s))

    # Project 1M linearly from measured 100K footprint (explicitly labeled as projection).
    s100 = next((r for r in results if r["scale"] == 100000), None)
    projection_1m = None
    if s100:
        hnsw_100 = next(c for c in s100["configs"] if c["family"] == "hnsw")
        ivf_100 = next(c for c in s100["configs"] if c["family"] == "ivfflat")
        projection_1m = {
            "status": "not_executed_safety_cap",
            "reason": (
                "Capped at 100K vectors on Apple M4 MacBook Air (16 GB unified memory, passive cooling) "
                "to avoid memory thrashing and sustained thermal throttling during HNSW graph build."
            ),
            "projected_heap_mb": round(s100["base_sizes_mb"]["heap_mb"] * 10, 0),
            "projected_hnsw_index_mb": round(hnsw_100["sizes_mb"]["index_mb"] * 10, 0),
            "projected_ivfflat_index_mb": round(ivf_100["sizes_mb"]["index_mb"] * 10, 0),
        }

    report = {
        "schema_version": 1,
        "milestone": "4-vector-database-scaling",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "workload_type": "synthetic_clustered_384d_unit_vectors (NOT semantic retrieval relevance)",
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_brand": subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
            "memory_bytes": int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()),
        },
        "scales": results,
        "projection_1m": projection_1m,
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_json = args.out_dir / "pgvector_scaling_report.json"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    # Render SVG for largest executed scale.
    largest = results[-1]
    pts = [
        {
            "family": c["family"],
            "label": c["label"],
            "p95_ms": c["unfiltered_latency_ms"]["p95"],
            "recall10": c["recall10_vs_exact"],
        }
        for c in largest["configs"]
    ]
    svg_path = args.out_dir / f"pgvector_recall_latency_{largest['scale'] // 1000}k.svg"
    _render_recall_latency_svg(
        pts,
        title=f"pgvector {largest['scale']:,} Vectors: ANN Recall@10 vs Latency p95",
        out_path=svg_path,
    )
    print(f"Wrote {out_json} and {svg_path}", flush=True)


if __name__ == "__main__":
    main()
