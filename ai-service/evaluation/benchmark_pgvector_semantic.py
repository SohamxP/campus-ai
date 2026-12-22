"""Task 4b: Realistic semantic pgvector benchmark (HNSW vs IVFFlat vs exact).

Reuses cached `sentence-transformers/all-MiniLM-L6-v2` embeddings (zero model
reload, zero paid API calls). Preserves `benchmarks/eval_m4/` verbatim as the
worst-case uniform-on-S^383 synthetic stress case.

Workloads:
1. `scifact_c600_real_17k`: 17,135 real SciFact c600_o100 chunk embeddings +
   300 real SciFact held-out test query embeddings.
2. `scifact_manifold_scaled_100k`: 100,000 vectors generated on the real
   embedding manifold (tiled real vectors + small isotropic jitter sigma=0.004,
   norm ≈ 0.078, cosine ≈ 0.997 to parent) + 300 real SciFact test queries.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import escape
import json
import math
from pathlib import Path
import platform
import subprocess
import time

import numpy as np
from pgvector.psycopg import register_vector
import psycopg

from evaluation.metrics import summarize_latency_ms


REPO_ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = REPO_ROOT / "benchmarks" / "datasets" / "beir_scifact" / ".emb_cache"
DEFAULT_OUT_DIR = REPO_ROOT / "benchmarks" / "eval_m4_semantic"
TOP_K = 10
SEED = 20261221


def _find_cached(prefix: str) -> Path:
    matches = sorted(CACHE_DIR.glob(f"{prefix}_*.npy"))
    if not matches:
        raise FileNotFoundError(f"Missing cached embedding matching {prefix}_*.npy in {CACHE_DIR}")
    return matches[-1]


def _load_real_embeddings() -> tuple[np.ndarray, np.ndarray, str, str]:
    doc_path = _find_cached("scifact_chunk_c600_o100")
    q_path = _find_cached("scifact_test_q")
    docs = np.load(doc_path).astype(np.float32)
    queries = np.load(q_path).astype(np.float32)
    docs /= np.linalg.norm(docs, axis=1, keepdims=True)
    queries /= np.linalg.norm(queries, axis=1, keepdims=True)
    return docs, queries, doc_path.name, q_path.name


def _build_scaled_manifold_100k(real_vecs: np.ndarray, target_n: int = 100000, sigma: float = 0.004) -> np.ndarray:
    rng = np.random.default_rng(SEED)
    n_real = len(real_vecs)
    reps = math.ceil(target_n / n_real)
    idx = np.tile(np.arange(n_real), reps)[:target_n]
    out = real_vecs[idx].copy()
    # Keep first n_real exact; apply tiny isotropic jitter to scaled copies so every vector is distinct
    # while preserving the intrinsic dimensionality & spectral structure of all-MiniLM-L6-v2.
    if target_n > n_real:
        noise = rng.standard_normal((target_n - n_real, real_vecs.shape[1])).astype(np.float32) * sigma
        out[n_real:] += noise
        out[n_real:] /= np.linalg.norm(out[n_real:], axis=1, keepdims=True)
    return out


def _setup_table(conn: psycopg.Connection, table: str, vecs: np.ndarray) -> float:
    t0 = time.perf_counter()
    with conn.cursor() as cur:
        cur.execute(f"DROP TABLE IF EXISTS {table}")
        cur.execute(f"CREATE TABLE {table} (id bigint PRIMARY KEY, embedding vector({vecs.shape[1]}) NOT NULL)")
        with cur.copy(f"COPY {table} (id, embedding) FROM STDIN (FORMAT BINARY)") as copy:
            copy.set_types(["int8", "vector"])
            for i in range(len(vecs)):
                copy.write_row((i, vecs[i]))
        cur.execute(f"ANALYZE {table}")
    conn.commit()
    return time.perf_counter() - t0


def _sizes_mb(conn: psycopg.Connection, table: str, idx_name: str | None = None) -> dict:
    with conn.cursor() as cur:
        cur.execute("SELECT pg_relation_size(%s), pg_total_relation_size(%s)", (table, table))
        heap_b, total_b = cur.fetchone()
        idx_b = 0
        if idx_name:
            cur.execute("SELECT pg_relation_size(%s)", (idx_name,))
            idx_b = cur.fetchone()[0]
    return {
        "heap_mb": round(heap_b / (1024 * 1024), 2),
        "index_mb": round(idx_b / (1024 * 1024), 2),
        "total_mb": round(total_b / (1024 * 1024), 2),
    }


def _run_queries(conn: psycopg.Connection, table: str, queries: np.ndarray, session_sql: list[str], k: int = TOP_K):
    ids: list[list[int]] = []
    lats: list[float] = []
    sql = f"SELECT id FROM {table} ORDER BY embedding <=> %s LIMIT %s"
    with conn.cursor() as cur:
        for stmt in session_sql:
            cur.execute(stmt)
        for q in queries:
            t0 = time.perf_counter()
            cur.execute(sql, (q, k))
            rows = cur.fetchall()
            lats.append((time.perf_counter() - t0) * 1000.0)
            ids.append([int(r[0]) for r in rows])
    return ids, summarize_latency_ms(lats)


def _explain_plan(conn: psycopg.Connection, table: str, query_vec: np.ndarray, session_sql: list[str]) -> dict:
    sql = f"EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT id FROM {table} ORDER BY embedding <=> %s LIMIT {TOP_K}"
    with conn.cursor() as cur:
        for stmt in session_sql:
            cur.execute(stmt)
        cur.execute(sql, (query_vec,))
        plan = cur.fetchone()[0][0]
    scans = []

    def walk(node: dict):
        nt = node.get("Node Type", "")
        if "Scan" in nt:
            scans.append(
                {
                    "node_type": nt,
                    "index_name": node.get("Index Name"),
                    "actual_rows": node.get("Actual Rows"),
                    "shared_hit_blocks": node.get("Shared Hit Blocks"),
                    "shared_read_blocks": node.get("Shared Read Blocks"),
                }
            )
        for ch in node.get("Plans", []):
            walk(ch)

    walk(plan["Plan"])
    return {
        "execution_time_ms": round(plan.get("Execution Time", 0.0), 3),
        "planning_time_ms": round(plan.get("Planning Time", 0.0), 3),
        "scans": scans,
    }


def _recall_vs_exact(exact_ids: list[list[int]], approx_ids: list[list[int]], k: int = TOP_K) -> float:
    scores = []
    for ex, ap in zip(exact_ids, approx_ids):
        ex_set = set(ex[:k])
        scores.append(len(ex_set.intersection(ap[:k])) / len(ex_set) if ex_set else 0.0)
    return round(sum(scores) / len(scores), 6) if scores else 0.0


def _pareto_frontier(configs: list[dict]) -> list[dict]:
    ordered = sorted(configs, key=lambda c: (c["latency_ms"]["p95"], -c["recall10_vs_exact"], c["label"]))
    front = []
    best = -1.0
    for c in ordered:
        if c["recall10_vs_exact"] > best:
            front.append(
                {
                    "label": c["label"],
                    "family": c["family"],
                    "recall10": c["recall10_vs_exact"],
                    "p95_ms": c["latency_ms"]["p95"],
                }
            )
            best = c["recall10_vs_exact"]
    return front


def _first_meeting(configs: list[dict], target: float) -> dict | None:
    eligible = [c for c in configs if c["family"] != "exact" and c["recall10_vs_exact"] >= target]
    if not eligible:
        return None
    best = min(eligible, key=lambda c: c["latency_ms"]["p95"])
    return {
        "label": best["label"],
        "family": best["family"],
        "recall10": best["recall10_vs_exact"],
        "p50_ms": best["latency_ms"]["p50"],
        "p95_ms": best["latency_ms"]["p95"],
        "qps": best["qps_1client"],
    }


def _render_pareto_svg(workloads: list[dict], out_path: Path) -> None:
    w, h = 820, 440
    pl, pr, pt, pb = 72, 36, 66, 64
    pw, ph = w - pl - pr, h - pt - pb
    # Plot the largest workload (100K scaled semantic)
    wl = workloads[-1]
    pts = [
        {"family": c["family"], "label": c["label"], "p95_ms": c["latency_ms"]["p95"], "recall10": c["recall10_vs_exact"]}
        for c in wl["configs"]
    ]
    xs = [max(p["p95_ms"], 0.05) for p in pts]
    ys = [p["recall10"] for p in pts]
    lxs = [math.log10(x) for x in xs]
    min_lx = math.floor(min(lxs) - 0.15)
    max_lx = math.ceil(max(lxs) + 0.15)
    min_y = max(0.0, math.floor((min(ys) - 0.05) * 20) / 20)
    max_y = 1.02

    def sx(v: float) -> float:
        return pl + ((math.log10(max(v, 0.05)) - min_lx) / (max_lx - min_lx)) * pw

    def sy(v: float) -> float:
        return pt + (1.0 - (v - min_y) / (max_y - min_y)) * ph

    colors = {"exact": "#111827", "hnsw": "#2563eb", "ivfflat": "#d97706"}
    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '<style>text{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;fill:#1f2937}'
        '.grid{stroke:#e5e7eb;stroke-dasharray:3,3}.axis{stroke:#9ca3af}.target{stroke:#059669;stroke-dasharray:5,4;stroke-width:1.2}'
        '.front{fill:none;stroke:#2563eb;stroke-width:1.8;stroke-dasharray:6,3}.lbl{font-size:9.5px}.tick{font-size:11px;fill:#6b7280}</style>',
        f'<rect width="{w}" height="{h}" fill="#fff"/>',
        f'<text x="{pl}" y="28" font-size="16" font-weight="600">Semantic pgvector Scaling ({wl["name"]}): Recall@10 vs Latency p95</text>',
        f'<text x="{pl}" y="48" font-size="12" fill="#4b5563">all-MiniLM-L6-v2 384-d embeddings, 300 real SciFact queries | Green lines: 0.90 &amp; 0.95 Recall@10 targets</text>',
    ]
    for i in range(6):
        v = min_y + (max_y - min_y) * (i / 5)
        y = sy(v)
        lines.append(f'<line class="grid" x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}"/>')
        lines.append(f'<text class="tick" x="{pl-8}" y="{y+4:.1f}" text-anchor="end">{v:.2f}</text>')
    for target in (0.90, 0.95):
        if min_y <= target <= max_y:
            y = sy(target)
            lines.append(f'<line class="target" x1="{pl}" y1="{y:.1f}" x2="{w-pr}" y2="{y:.1f}"/>')
            lines.append(f'<text x="{w-pr-2}" y="{y-4:.1f}" font-size="10" fill="#059669" text-anchor="end">target {target:.2f}</text>')
    for exp in range(int(min_lx), int(max_lx) + 1):
        val = 10.0 ** exp
        x = sx(val)
        if pl <= x <= w - pr:
            lines.append(f'<line class="grid" x1="{x:.1f}" y1="{pt}" x2="{x:.1f}" y2="{h-pb}"/>')
            lines.append(f'<text class="tick" x="{x:.1f}" y="{h-pb+18}" text-anchor="middle">{val:g}</text>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{pt}" x2="{pl}" y2="{h-pb}"/>')
    lines.append(f'<line class="axis" x1="{pl}" y1="{h-pb}" x2="{w-pr}" y2="{h-pb}"/>')
    lines.append(f'<text x="{pl+pw/2:.1f}" y="{h-18}" font-size="12" text-anchor="middle">Query Latency p95 (ms, log scale — lower is better)</text>')
    lines.append(f'<text transform="translate(20,{pt+ph/2:.1f}) rotate(-90)" font-size="12" text-anchor="middle">ANN Recall@10 vs Exact</text>')

    front = _pareto_frontier(wl["configs"])
    if len(front) >= 2:
        pts_str = " ".join(f"{sx(p['p95_ms']):.1f},{sy(p['recall10']):.1f}" for p in front)
        lines.append(f'<polyline class="front" points="{pts_str}"/>')

    for idx, p in enumerate(pts):
        x, y = sx(p["p95_ms"]), sy(p["recall10"])
        col = colors.get(p["family"], "#6b7280")
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4.5" fill="{col}"/>')
        if p["label"] in {f["label"] for f in front} or p["family"] == "exact":
            anchor = "end" if x > w - pr - 110 else "start"
            dx = -7 if anchor == "end" else 7
            dy = -6 if idx % 2 == 0 else 12
            lines.append(f'<text class="lbl" x="{x+dx:.1f}" y="{y+dy:.1f}" text-anchor="{anchor}">{escape(p["label"])}</text>')

    lx_pos = pl
    for fam, col in colors.items():
        lines.append(f'<circle cx="{lx_pos+6}" cy="{h-38}" r="4.5" fill="{col}"/>')
        lines.append(f'<text class="tick" x="{lx_pos+15}" y="{h-34}">{fam.upper()}</text>')
        lx_pos += 90
    lines.append("</svg>")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def run_workload(
    dsn: str,
    name: str,
    doc_vecs: np.ndarray,
    query_vecs: np.ndarray,
    hnsw_ef_values: list[int],
    ivf_probes_values: list[int],
    description: str,
) -> dict:
    n = len(doc_vecs)
    lists = max(16, round(math.sqrt(n)))
    table = f"sem_bench_{name}"
    print(f"[4b] === {name} (N={n:,}, Q={len(query_vecs)}) ===", flush=True)

    with psycopg.connect(dsn, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
            cur.execute("SHOW server_version")
            pg_ver = cur.fetchone()[0]
            cur.execute("SELECT extversion FROM pg_extension WHERE extname='vector'")
            pgv_ver = cur.fetchone()[0]
        register_vector(conn)

        load_s = _setup_table(conn, table, doc_vecs)
        base_sz = _sizes_mb(conn, table)

        # Exact baseline
        exact_sql = ["SET enable_indexscan = off", "SET enable_bitmapscan = off"]
        ex_ids, ex_lat = _run_queries(conn, table, query_vecs, exact_sql)
        ex_exp = _explain_plan(conn, table, query_vecs[0], exact_sql)
        configs = [
            {
                "family": "exact",
                "label": "exact_seq",
                "build_seconds": 0.0,
                "sizes_mb": base_sz,
                "recall10_vs_exact": 1.0,
                "latency_ms": ex_lat,
                "qps_1client": round(1000.0 / (ex_lat["mean"] or 0.001), 2),
                "explain": ex_exp,
            }
        ]
        print(f"  exact_seq: p50={ex_lat['p50']}ms p95={ex_lat['p95']}ms scan={ex_exp['scans'][0]['node_type']}", flush=True)

        # IVFFlat
        ivf_idx = f"idx_{table}_ivf"
        with conn.cursor() as cur:
            cur.execute("RESET enable_indexscan; RESET enable_bitmapscan;")
            t0 = time.perf_counter()
            cur.execute(f"CREATE INDEX {ivf_idx} ON {table} USING ivfflat (embedding vector_cosine_ops) WITH (lists = {lists})")
            ivf_build_s = time.perf_counter() - t0
            cur.execute(f"ANALYZE {table}")
        ivf_sz = _sizes_mb(conn, table, ivf_idx)
        print(f"  IVFFlat (lists={lists}) built in {ivf_build_s:.2f}s (idx={ivf_sz['index_mb']} MB)", flush=True)

        for probes in ivf_probes_values:
            ssql = ["SET enable_seqscan = off", f"SET ivfflat.probes = {probes}"]
            ids, lat = _run_queries(conn, table, query_vecs, ssql)
            rec = _recall_vs_exact(ex_ids, ids)
            exp = _explain_plan(conn, table, query_vecs[0], ssql) if probes in (10, 40) else None
            configs.append(
                {
                    "family": "ivfflat",
                    "label": f"ivfflat_p{probes}",
                    "lists": lists,
                    "probes": probes,
                    "build_seconds": round(ivf_build_s, 3),
                    "sizes_mb": ivf_sz,
                    "recall10_vs_exact": rec,
                    "latency_ms": lat,
                    "qps_1client": round(1000.0 / (lat["mean"] or 0.001), 2),
                    "explain": exp,
                }
            )
            print(f"    ivfflat_p{probes:<3}: R@10={rec:.4f} p50={lat['p50']:.3f}ms p95={lat['p95']:.3f}ms", flush=True)

        with conn.cursor() as cur:
            cur.execute(f"DROP INDEX {ivf_idx}")

        # HNSW
        hnsw_idx = f"idx_{table}_hnsw"
        with conn.cursor() as cur:
            cur.execute("SET maintenance_work_mem = '1GB'")
            t0 = time.perf_counter()
            cur.execute(f"CREATE INDEX {hnsw_idx} ON {table} USING hnsw (embedding vector_cosine_ops) WITH (m = 16, ef_construction = 64)")
            hnsw_build_s = time.perf_counter() - t0
            cur.execute(f"ANALYZE {table}")
        hnsw_sz = _sizes_mb(conn, table, hnsw_idx)
        print(f"  HNSW (m=16, efc=64) built in {hnsw_build_s:.2f}s (idx={hnsw_sz['index_mb']} MB)", flush=True)

        for ef_s in hnsw_ef_values:
            ssql = ["SET enable_seqscan = off", f"SET hnsw.ef_search = {ef_s}"]
            ids, lat = _run_queries(conn, table, query_vecs, ssql)
            rec = _recall_vs_exact(ex_ids, ids)
            exp = _explain_plan(conn, table, query_vecs[0], ssql) if ef_s in (40, 100) else None
            configs.append(
                {
                    "family": "hnsw",
                    "label": f"hnsw_ef{ef_s}",
                    "m": 16,
                    "ef_construction": 64,
                    "ef_search": ef_s,
                    "build_seconds": round(hnsw_build_s, 3),
                    "sizes_mb": hnsw_sz,
                    "recall10_vs_exact": rec,
                    "latency_ms": lat,
                    "qps_1client": round(1000.0 / (lat["mean"] or 0.001), 2),
                    "explain": exp,
                }
            )
            print(f"    hnsw_ef{ef_s:<4}: R@10={rec:.4f} p50={lat['p50']:.3f}ms p95={lat['p95']:.3f}ms", flush=True)

        with conn.cursor() as cur:
            cur.execute(f"DROP TABLE IF EXISTS {table}")

    return {
        "name": name,
        "description": description,
        "scale": n,
        "query_count": len(query_vecs),
        "postgres_version": pg_ver,
        "pgvector_version": pgv_ver,
        "load_seconds": round(load_s, 3),
        "base_sizes_mb": base_sz,
        "configs": configs,
        "pareto_frontier": _pareto_frontier(configs),
        "best_meeting_recall_0_90": _first_meeting(configs, 0.90),
        "best_meeting_recall_0_95": _first_meeting(configs, 0.95),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dsn", required=True)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()

    real_docs, real_queries, doc_cache_file, q_cache_file = _load_real_embeddings()
    scaled_100k = _build_scaled_manifold_100k(real_docs, target_n=100000, sigma=0.004)

    w1 = run_workload(
        args.dsn,
        "scifact_c600_real_17k",
        real_docs,
        real_queries,
        hnsw_ef_values=[10, 20, 40, 64, 100, 160, 240],
        ivf_probes_values=[1, 3, 5, 10, 20, 40, 65],
        description="Unmodified cached all-MiniLM-L6-v2 embeddings of 17,135 SciFact c600_o100 chunks.",
    )
    w2 = run_workload(
        args.dsn,
        "scifact_manifold_scaled_100k",
        scaled_100k,
        real_queries,
        hnsw_ef_values=[10, 20, 40, 64, 100, 160, 240],
        ivf_probes_values=[1, 5, 10, 20, 40, 60, 100],
        description="100K vectors on real all-MiniLM-L6-v2 manifold (tiled real chunks + sigma=0.004 jitter, cos≈0.997 to parent) queried by 300 real held-out SciFact test queries.",
    )

    hnsw_100 = next(c for c in w2["configs"] if c["family"] == "hnsw")
    ivf_100 = next(c for c in w2["configs"] if c["family"] == "ivfflat")
    report = {
        "schema_version": 1,
        "task": "4b-realistic-semantic-pgvector-benchmark",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
        "embedding_revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "source_cache_files": {"docs": doc_cache_file, "queries": q_cache_file},
        "preserved_stress_case": "benchmarks/eval_m4/pgvector_scaling_report.json",
        "hardware": {
            "platform": platform.platform(),
            "machine": platform.machine(),
            "cpu_brand": subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip(),
            "memory_bytes": int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()),
        },
        "workloads": [w1, w2],
        "projection_1m": {
            "status": "not_executed_safety_cap",
            "reason": "Capped at 100K on 16 GB unified memory (passive cooling) to avoid HNSW build thrashing/thermal throttling.",
            "projected_heap_mb": round(w2["base_sizes_mb"]["heap_mb"] * 10, 0),
            "projected_hnsw_index_mb": round(hnsw_100["sizes_mb"]["index_mb"] * 10, 0),
            "projected_ivfflat_index_mb": round(ivf_100["sizes_mb"]["index_mb"] * 10, 0),
            "projected_hnsw_build_seconds_approx": round(hnsw_100["build_seconds"] * 10, 1),
        },
    }
    args.out_dir.mkdir(parents=True, exist_ok=True)
    out_json = args.out_dir / "pgvector_semantic_report.json"
    out_svg = args.out_dir / "pgvector_semantic_pareto.svg"
    out_json.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    _render_pareto_svg([w1, w2], out_svg)
    print(f"Wrote {out_json} and {out_svg}", flush=True)


if __name__ == "__main__":
    main()
