"""Reusable retrieval, fusion, chunk-pooling, and Pareto helpers for Milestone 3."""

from __future__ import annotations

from collections import defaultdict
from html import escape
from pathlib import Path
from typing import Mapping, Sequence


def rrf_fuse(
    ranked_lists: Sequence[Sequence[tuple[str, float]]],
    weights: Sequence[float] | None = None,
    k_rrf: int = 60,
    top_k: int = 10,
) -> list[tuple[str, float]]:
    """Reciprocal Rank Fusion supporting optional per-retriever weights."""
    if not ranked_lists:
        return []
    if weights is None:
        weights = [1.0] * len(ranked_lists)
    if len(weights) != len(ranked_lists):
        raise ValueError("weights length must match ranked_lists length")
    if k_rrf <= 0:
        raise ValueError("k_rrf must be positive")

    scores: dict[str, float] = defaultdict(float)
    for weight, rlist in zip(weights, ranked_lists):
        if weight == 0.0:
            continue
        for rank, (doc_id, _) in enumerate(rlist, start=1):
            scores[doc_id] += weight / (k_rrf + rank)

    ordered = sorted(scores.items(), key=lambda item: (-item[1], item[0]))
    return ordered[:top_k]


def max_pool_by_doc(
    chunk_hits: Sequence[tuple[str, float]],
    chunk_to_doc: Mapping[str, str],
    top_k: int = 10,
) -> list[tuple[str, float]]:
    """Aggregate chunk-level hits to unique document IDs using max score."""
    best: dict[str, float] = {}
    for chunk_id, score in chunk_hits:
        doc_id = chunk_to_doc[chunk_id]
        prev = best.get(doc_id)
        if prev is None or score > prev:
            best[doc_id] = float(score)
    ordered = sorted(best.items(), key=lambda item: (-item[1], item[0]))
    return ordered[:top_k]


def compute_pareto_frontier(points: Sequence[dict]) -> list[dict]:
    """Return non-dominated points maximizing `ndcg10` and minimizing `p95_ms`."""
    ordered = sorted(points, key=lambda p: (p["p95_ms"], -p["ndcg10"], p["name"]))
    frontier: list[dict] = []
    best_ndcg = -1.0
    for pt in ordered:
        if pt["ndcg10"] > best_ndcg:
            frontier.append(pt)
            best_ndcg = pt["ndcg10"]
    return frontier


def render_pareto_svg(
    points: Sequence[dict],
    title: str,
    subtitle: str,
    out_path: Path,
) -> None:
    """Render a crisp stdlib-only SVG scatter plot with quality-latency Pareto frontier."""
    width, height = 760, 440
    pad_l, pad_r, pad_t, pad_b = 72, 36, 66, 64
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    xs = [max(float(p["p95_ms"]), 0.01) for p in points]
    ys = [float(p["ndcg10"]) for p in points]
    import math

    log_xs = [math.log10(x) for x in xs]
    min_lx = math.floor(min(log_xs) - 0.15)
    max_lx = math.ceil(max(log_xs) + 0.15)
    if max_lx <= min_lx:
        max_lx = min_lx + 1.0

    min_y = max(0.0, math.floor((min(ys) - 0.04) * 20) / 20)
    max_y = min(1.0, math.ceil((max(ys) + 0.04) * 20) / 20)
    if max_y <= min_y:
        max_y = min(1.0, min_y + 0.1)

    def sx(p95: float) -> float:
        lx = math.log10(max(p95, 0.01))
        return pad_l + ((lx - min_lx) / (max_lx - min_lx)) * plot_w

    def sy(ndcg: float) -> float:
        return pad_t + (1.0 - (ndcg - min_y) / (max_y - min_y)) * plot_h

    frontier = compute_pareto_frontier(points)
    frontier_names = {p["name"] for p in frontier}

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
        '<style>',
        'text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; fill: #1f2937; }',
        '.axis { stroke: #9ca3af; stroke-width: 1; }',
        '.grid { stroke: #e5e7eb; stroke-width: 1; stroke-dasharray: 3,3; }',
        '.frontier { fill: none; stroke: #2563eb; stroke-width: 2; stroke-dasharray: 6,3; }',
        '.lbl { font-size: 11px; fill: #374151; }',
        '.tick { font-size: 11px; fill: #6b7280; }',
        '</style>',
        f'<rect width="{width}" height="{height}" fill="#ffffff"/>',
        f'<text x="{pad_l}" y="28" font-size="16" font-weight="600">{escape(title)}</text>',
        f'<text x="{pad_l}" y="48" font-size="12" fill="#4b5563">{escape(subtitle)}</text>',
    ]

    # Grid & y ticks
    steps = 5
    for i in range(steps + 1):
        val = min_y + (max_y - min_y) * (i / steps)
        y = sy(val)
        lines.append(f'<line class="grid" x1="{pad_l}" y1="{y:.1f}" x2="{width - pad_r}" y2="{y:.1f}"/>')
        lines.append(f'<text class="tick" x="{pad_l - 8}" y="{y + 4:.1f}" text-anchor="end">{val:.2f}</text>')

    # Log x ticks (10^k)
    for exp in range(int(min_lx), int(max_lx) + 1):
        val = 10.0 ** exp
        x = sx(val)
        if pad_l <= x <= width - pad_r:
            lines.append(f'<line class="grid" x1="{x:.1f}" y1="{pad_t}" x2="{x:.1f}" y2="{height - pad_b}"/>')
            label = f"{val:g}"
            lines.append(f'<text class="tick" x="{x:.1f}" y="{height - pad_b + 18}" text-anchor="middle">{label}</text>')

    # Axes
    lines.append(f'<line class="axis" x1="{pad_l}" y1="{pad_t}" x2="{pad_l}" y2="{height - pad_b}"/>')
    lines.append(f'<line class="axis" x1="{pad_l}" y1="{height - pad_b}" x2="{width - pad_r}" y2="{height - pad_b}"/>')
    lines.append(
        f'<text x="{pad_l + plot_w / 2:.1f}" y="{height - 18}" font-size="12" text-anchor="middle">'
        'Query Latency p95 (ms, log scale — lower is better)</text>'
    )
    lines.append(
        f'<text transform="translate(20,{pad_t + plot_h / 2:.1f}) rotate(-90)" '
        'font-size="12" text-anchor="middle">nDCG@10 (higher is better)</text>'
    )

    # Frontier polyline
    if len(frontier) >= 2:
        pts_str = " ".join(f"{sx(p['p95_ms']):.1f},{sy(p['ndcg10']):.1f}" for p in frontier)
        lines.append(f'<polyline class="frontier" points="{pts_str}"/>')

    # Data points
    for idx, p in enumerate(points):
        x = sx(p["p95_ms"])
        y = sy(p["ndcg10"])
        is_front = p["name"] in frontier_names
        fill = "#2563eb" if is_front else "#6b7280"
        radius = 6 if is_front else 5
        lines.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{radius}" fill="{fill}"/>')
        anchor = "end" if x > width - pad_r - 130 else "start"
        dx = -9 if anchor == "end" else 9
        dy = -8 if idx % 2 == 0 else 14
        lines.append(
            f'<text class="lbl" x="{x + dx:.1f}" y="{y + dy:.1f}" text-anchor="{anchor}">'
            f'{escape(p["name"])} ({p["ndcg10"]:.3f}, {p["p95_ms"]:.1f}ms)</text>'
        )

    # Legend
    lines.append(f'<circle cx="{pad_l + 8}" cy="{height - 40}" r="5" fill="#2563eb"/>')
    lines.append(f'<text class="tick" x="{pad_l + 18}" y="{height - 36}">Pareto-optimal</text>')
    lines.append(f'<circle cx="{pad_l + 120}" cy="{height - 40}" r="5" fill="#6b7280"/>')
    lines.append(f'<text class="tick" x="{pad_l + 130}" y="{height - 36}">Dominated</text>')
    lines.append('</svg>')

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
