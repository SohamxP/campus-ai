"""Milestone 3: Reproducible retrieval & ranking optimization benchmark.

Rules enforced:
- Runs 100% locally with cached HuggingFace models (set HF_HUB_OFFLINE=1
  TRANSFORMERS_OFFLINE=1). Zero paid API calls.
- All hyperparameter selection happens strictly on the `dev` split.
- Selected configurations are evaluated once on untouched held-out `test` splits.
- Preserves negative results, timing boundaries, peak RSS memory, Pareto SVG,
  and concrete failure examples.
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import resource
import sys
import time

import numpy as np

from app.services.pdf_service import chunk_text
from evaluation.metrics import evaluate_ranking, ndcg_at_k, summarize_latency_ms
from evaluation.retrieval_components import (
    compute_pareto_frontier,
    max_pool_by_doc,
    render_pareto_svg,
    rrf_fuse,
)
from evaluation.run_benchmark import BM25Index, load_dataset_split


REPO_ROOT = Path(__file__).resolve().parents[2]
SCIFACT_DIR = REPO_ROOT / "benchmarks" / "datasets" / "beir_scifact"
SYNTHETIC_DIR = REPO_ROOT / "benchmarks" / "datasets" / "campus_synthetic"
DEFAULT_OUT_DIR = REPO_ROOT / "benchmarks" / "eval_m3"

EMBED_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
RERANK_MODEL_NAME = "cross-encoder/ms-marco-MiniLM-L-6-v2"


def _peak_rss_mb() -> float:
    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes; Linux reports kilobytes.
    if sys.platform == "darwin":
        return round(rss / (1024 * 1024), 2)
    return round(rss / 1024, 2)


def _cached_revision(model_id: str) -> str | None:
    snap = (
        Path.home()
        / ".cache"
        / "huggingface"
        / "hub"
        / f"models--{model_id.replace('/', '--')}"
        / "snapshots"
    )
    if not snap.is_dir():
        return None
    dirs = sorted(p.name for p in snap.iterdir() if p.is_dir())
    return dirs[-1] if dirs else None


def _cache_key(texts: list[str], model_name: str, tag: str) -> str:
    h = hashlib.sha256()
    h.update(model_name.encode("utf-8"))
    h.update(tag.encode("utf-8"))
    for t in texts:
        h.update(len(t).to_bytes(4, "little", signed=False))
        h.update(t[:128].encode("utf-8", errors="ignore"))
    return h.hexdigest()[:16]


def encode_with_cache(
    model,
    texts: list[str],
    cache_dir: Path,
    tag: str,
    batch_size: int = 64,
) -> tuple[np.ndarray, float, bool]:
    cache_dir.mkdir(parents=True, exist_ok=True)
    key = _cache_key(texts, EMBED_MODEL_NAME, tag)
    npy_path = cache_dir / f"{tag}_{key}.npy"
    if npy_path.exists():
        t0 = time.perf_counter()
        arr = np.load(npy_path)
        return arr, (time.perf_counter() - t0) * 1000.0, True

    t0 = time.perf_counter()
    arr = model.encode(
        texts,
        normalize_embeddings=True,
        batch_size=batch_size,
        show_progress_bar=False,
        convert_to_numpy=True,
    ).astype(np.float32)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    np.save(npy_path, arr)
    return arr, elapsed_ms, False


def dense_search(
    query_vec: np.ndarray,
    doc_matrix: np.ndarray,
    doc_ids: list[str],
    top_k: int,
) -> list[tuple[str, float]]:
    scores = doc_matrix @ query_vec
    k = min(top_k, len(doc_ids))
    if k == len(doc_ids):
        idxs = np.argsort(-scores)
    else:
        part = np.argpartition(-scores, k)[:k]
        idxs = part[np.argsort(-scores[part])]
    return [(doc_ids[int(i)], float(scores[int(i)])) for i in idxs[:k]]


def chunk_corpus(
    corpus_docs: list[dict],
    chunk_size: int,
    overlap: int,
) -> tuple[list[str], list[str], dict[str, str]]:
    chunk_ids: list[str] = []
    chunk_texts: list[str] = []
    chunk_to_doc: dict[str, str] = {}
    for doc in corpus_docs:
        parts = chunk_text(doc["text"], chunk_size=chunk_size, overlap=overlap)
        if not parts:
            parts = [doc["text"]]
        for i, p in enumerate(parts):
            cid = f"{doc['doc_id']}#{i}"
            chunk_ids.append(cid)
            chunk_texts.append(p)
            chunk_to_doc[cid] = doc["doc_id"]
    return chunk_ids, chunk_texts, chunk_to_doc


def _eval_hits_dict(
    ranked_hits: dict[str, list[tuple[str, float]]],
    qrels: dict,
    queries: list[dict],
    latencies_ms: list[float],
    k_values: tuple[int, ...] = (1, 3, 5, 10),
) -> dict:
    cats = {q["query_id"]: q.get("category", "uncategorized") for q in queries}
    hard_negs = {
        q["query_id"]: q["hard_negatives"]
        for q in queries
        if q.get("hard_negatives")
    }
    return evaluate_ranking(
        ranked_by_query={qid: [d for d, _ in hits] for qid, hits in ranked_hits.items()},
        qrels=qrels,
        k_values=k_values,
        latencies_ms=latencies_ms,
        query_categories=cats,
        query_scores_by_id={qid: [s for _, s in hits] for qid, hits in ranked_hits.items()},
        hard_negatives_by_query=hard_negs,
    )


def _compact_summary(name: str, eval_res: dict, extra: dict | None = None) -> dict:
    ans = eval_res["answerable"]
    lat = eval_res["latency_ms"]
    mean_ms = lat["mean"] or 0.001
    row = {
        "name": name,
        "query_count": ans["query_count"],
        "hit_at_k": ans["hit_at_k"],
        "recall_at_k": ans["recall_at_k"],
        "ndcg_at_k": ans["ndcg_at_k"],
        "mrr": ans["mrr"],
        "latency_ms": lat,
        "throughput_qps": round(1000.0 / mean_ms, 2),
        "estimated_api_cost_usd": 0.0,
    }
    if extra:
        row.update(extra)
    return row


def run_all(out_dir: Path = DEFAULT_OUT_DIR) -> dict:
    from sentence_transformers import CrossEncoder, SentenceTransformer

    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

    rss_start_mb = _peak_rss_mb()
    t_load = time.perf_counter()
    embedder = SentenceTransformer(EMBED_MODEL_NAME)
    embed_load_ms = (time.perf_counter() - t_load) * 1000.0
    rss_after_embed_mb = _peak_rss_mb()

    t_load = time.perf_counter()
    reranker = CrossEncoder(RERANK_MODEL_NAME, max_length=256)
    rerank_load_ms = (time.perf_counter() - t_load) * 1000.0
    rss_after_rerank_mb = _peak_rss_mb()

    # Load BEIR SciFact corpus, dev, and test.
    sf_corpus, sf_dev_q, sf_dev_qrels = load_dataset_split(SCIFACT_DIR, "dev")
    _, sf_test_q, sf_test_qrels = load_dataset_split(SCIFACT_DIR, "test")
    sf_doc_ids = [d["doc_id"] for d in sf_corpus]
    sf_texts = [d["text"] for d in sf_corpus]
    sf_text_by_id = {d["doc_id"]: d["text"] for d in sf_corpus}
    sf_cache = SCIFACT_DIR / ".emb_cache"

    sf_doc_embs, sf_doc_enc_ms, sf_doc_cached = encode_with_cache(
        embedder, sf_texts, sf_cache, tag="scifact_doc"
    )
    sf_dev_q_embs, sf_dev_q_enc_ms, _ = encode_with_cache(
        embedder, [q["question"] for q in sf_dev_q], sf_cache, tag="scifact_dev_q"
    )
    sf_test_q_embs, _, _ = encode_with_cache(
        embedder, [q["question"] for q in sf_test_q], sf_cache, tag="scifact_test_q"
    )

    # Precompute dense query timing honestly (single-query encode latency on dev/test sample).
    def measure_single_embed_ms(queries: list[dict], limit: int = 100) -> list[float]:
        lat = []
        for q in queries[:limit]:
            t0 = time.perf_counter()
            embedder.encode(q["question"], normalize_embeddings=True, show_progress_bar=False)
            lat.append((time.perf_counter() - t0) * 1000.0)
        return lat

    sf_test_embed_sample = measure_single_embed_ms(sf_test_q, limit=100)
    mean_embed_ms = float(np.mean(sf_test_embed_sample))

    # =========================================================================
    # A. DEV-ONLY SWEEPS (strictly on beir_scifact/dev, n=200)
    # =========================================================================
    bm25_sweep = []
    bm25_dev_indices = {}
    for k1, b in [(0.9, 0.4), (1.2, 0.75), (1.5, 0.75), (2.0, 0.9)]:
        idx = BM25Index(sf_doc_ids, sf_texts, k1=k1, b=b)
        hits = {}
        lats = []
        for q in sf_dev_q:
            t0 = time.perf_counter()
            hits[q["query_id"]] = idx.search(q["question"], top_k=100)
            lats.append((time.perf_counter() - t0) * 1000.0)
        res = _eval_hits_dict(hits, sf_dev_qrels, sf_dev_q, lats)
        bm25_sweep.append(
            _compact_summary(f"bm25_k1={k1}_b={b}", res, {"k1": k1, "b": b})
        )
        bm25_dev_indices[(k1, b)] = (idx, hits)

    best_bm25_row = max(bm25_sweep, key=lambda r: r["ndcg_at_k"]["10"])
    best_bm25_params = (best_bm25_row["k1"], best_bm25_row["b"])
    _, best_bm25_dev_hits = bm25_dev_indices[best_bm25_params]

    # Dense baseline on dev (top-100 cached for fusion sweeps).
    dense_dev_hits = {}
    dense_dev_lats = []
    for i, q in enumerate(sf_dev_q):
        t0 = time.perf_counter()
        dense_dev_hits[q["query_id"]] = dense_search(sf_dev_q_embs[i], sf_doc_embs, sf_doc_ids, top_k=100)
        dense_dev_lats.append(mean_embed_ms + (time.perf_counter() - t0) * 1000.0)
    dense_dev_summary = _compact_summary(
        "dense_minilm", _eval_hits_dict(dense_dev_hits, sf_dev_qrels, sf_dev_q, dense_dev_lats)
    )

    # RRF sweep on dev (k_rrf, pool size, dense weight).
    rrf_sweep = []
    for k_rrf in (10, 30, 60, 100):
        for pool in (20, 50, 100):
            for w_dense in (0.3, 0.5, 0.7):
                w_bm25 = round(1.0 - w_dense, 2)
                fused = {}
                lats = []
                for q in sf_dev_q:
                    qid = q["query_id"]
                    t0 = time.perf_counter()
                    fused[qid] = rrf_fuse(
                        [dense_dev_hits[qid][:pool], best_bm25_dev_hits[qid][:pool]],
                        weights=[w_dense, w_bm25],
                        k_rrf=k_rrf,
                        top_k=100,
                    )
                    lats.append((time.perf_counter() - t0) * 1000.0)
                res = _eval_hits_dict(fused, sf_dev_qrels, sf_dev_q, lats)
                rrf_sweep.append(
                    {
                        "k_rrf": k_rrf,
                        "pool": pool,
                        "w_dense": w_dense,
                        "w_bm25": w_bm25,
                        "ndcg10": res["answerable"]["ndcg_at_k"]["10"],
                        "recall10": res["answerable"]["recall_at_k"]["10"],
                        "mrr10": res["answerable"]["mrr"],
                    }
                )

    best_rrf_cfg = max(rrf_sweep, key=lambda r: r["ndcg10"])

    # Chunk size / overlap sweep on dev (dense + BM25, max-pooled to doc_id).
    # For full_abstract and c1200_o200, evaluate across all 5,183 SciFact docs (cached).
    # For finer chunks (c600_o100, c400_o80), evaluate BM25 on all 5,183 docs and dense
    # on a deterministic 1,000-doc subset (all dev-relevant docs + deterministic distractors)
    # to bound CPU runtime & thermals on Apple M4 passive cooling.
    import random

    print("[M3] Running dev chunking sweep...", flush=True)
    dev_rel_ids = {did for rel in sf_dev_qrels.values() for did in rel}
    rng = random.Random(20261221)
    distractor_pool = sorted(set(sf_doc_ids) - dev_rel_ids)
    subset_ids = dev_rel_ids | set(
        rng.sample(distractor_pool, max(0, 1000 - len(dev_rel_ids)))
    )
    sf_subset_corpus = [d for d in sf_corpus if d["doc_id"] in subset_ids]

    chunk_sweep = []
    # Also compute full_abstract dense nDCG@10 on the exact same 1,000-doc subset
    # so fine-chunk dense scores are strictly apples-to-apples.
    sub_doc_indices = [i for i, d in enumerate(sf_corpus) if d["doc_id"] in subset_ids]
    sub_doc_ids = [sf_doc_ids[i] for i in sub_doc_indices]
    sub_doc_embs = sf_doc_embs[sub_doc_indices]
    sub_full_res = _eval_hits_dict(
        {
            q["query_id"]: dense_search(sf_dev_q_embs[i], sub_doc_embs, sub_doc_ids, top_k=10)
            for i, q in enumerate(sf_dev_q)
        },
        sf_dev_qrels,
        sf_dev_q,
        [],
    )
    sub_full_ndcg10 = sub_full_res["answerable"]["ndcg_at_k"]["10"]

    for label, csize, ovlp, full_dense in [
        ("full_abstract", None, None, True),
        ("c1200_o200", 1200, 200, True),
        ("c600_o100", 600, 100, False),
        ("c400_o80", 400, 80, False),
    ]:
        if csize is None:
            chunk_sweep.append(
                {
                    "config": label,
                    "chunk_count_full": len(sf_corpus),
                    "dense_corpus_docs": len(sf_corpus),
                    "bm25_ndcg10_full": best_bm25_row["ndcg_at_k"]["10"],
                    "dense_ndcg10_full": dense_dev_summary["ndcg_at_k"]["10"],
                    "dense_ndcg10_sub1k": sub_full_ndcg10,
                }
            )
            continue
        cids, ctexts, c2d = chunk_corpus(sf_corpus, chunk_size=csize, overlap=ovlp)
        c_bm25 = BM25Index(cids, ctexts, k1=best_bm25_params[0], b=best_bm25_params[1])
        bm25_pooled = {
            q["query_id"]: max_pool_by_doc(c_bm25.search(q["question"], top_k=60), c2d, top_k=10)
            for q in sf_dev_q
        }
        b_res = _eval_hits_dict(bm25_pooled, sf_dev_qrels, sf_dev_q, [])

        dense_full_val = None
        if full_dense:
            c_embs_full, _, _ = encode_with_cache(
                embedder, ctexts, sf_cache, tag=f"scifact_chunk_{label}", batch_size=128
            )
            dense_full_res = _eval_hits_dict(
                {
                    q["query_id"]: max_pool_by_doc(
                        dense_search(sf_dev_q_embs[i], c_embs_full, cids, top_k=60), c2d, top_k=10
                    )
                    for i, q in enumerate(sf_dev_q)
                },
                sf_dev_qrels,
                sf_dev_q,
                [],
            )
            dense_full_val = dense_full_res["answerable"]["ndcg_at_k"]["10"]
            keep_idx = [i for i, cid in enumerate(cids) if c2d[cid] in subset_ids]
            d_cids = [cids[i] for i in keep_idx]
            d_c2d = {cid: c2d[cid] for cid in d_cids}
            c_embs_sub = c_embs_full[keep_idx]
        else:
            d_cids, d_ctexts, d_c2d = chunk_corpus(sf_subset_corpus, chunk_size=csize, overlap=ovlp)
            c_embs_sub, _, _ = encode_with_cache(
                embedder, d_ctexts, sf_cache, tag=f"scifact_sub1k_{label}", batch_size=128
            )

        dense_sub_res = _eval_hits_dict(
            {
                q["query_id"]: max_pool_by_doc(
                    dense_search(sf_dev_q_embs[i], c_embs_sub, d_cids, top_k=60), d_c2d, top_k=10
                )
                for i, q in enumerate(sf_dev_q)
            },
            sf_dev_qrels,
            sf_dev_q,
            [],
        )
        chunk_sweep.append(
            {
                "config": label,
                "chunk_count_full": len(cids),
                "dense_sub1k_chunk_count": len(d_cids),
                "bm25_ndcg10_full": b_res["answerable"]["ndcg_at_k"]["10"],
                "dense_ndcg10_full": dense_full_val,
                "dense_ndcg10_sub1k": dense_sub_res["answerable"]["ndcg_at_k"]["10"],
            }
        )
        print(
            f"  {label}: bm25_full={b_res['answerable']['ndcg_at_k']['10']:.4f} "
            f"dense_sub1k={dense_sub_res['answerable']['ndcg_at_k']['10']:.4f}",
            flush=True,
        )

    # Reranker candidate budget sweep on dev (using best RRF candidates).
    best_dev_fused = {
        q["query_id"]: rrf_fuse(
            [
                dense_dev_hits[q["query_id"]][: best_rrf_cfg["pool"]],
                best_bm25_dev_hits[q["query_id"]][: best_rrf_cfg["pool"]],
            ],
            weights=[best_rrf_cfg["w_dense"], best_rrf_cfg["w_bm25"]],
            k_rrf=best_rrf_cfg["k_rrf"],
            top_k=40,
        )
        for q in sf_dev_q
    }
    # Score top-40 once on dev to sweep C=10, 20, 40 cleanly without duplicate forward passes.
    print("[M3] Scoring dev reranker budget sweep (C=10,20,40; max_length=256)...", flush=True)
    dev_rerank_scores: dict[str, dict[str, float]] = {}
    t_rr_dev = time.perf_counter()
    for idx, q in enumerate(sf_dev_q, start=1):
        qid = q["query_id"]
        cands = best_dev_fused[qid]
        pairs = [[q["question"], sf_text_by_id[did]] for did, _ in cands]
        preds = reranker.predict(pairs, batch_size=32, show_progress_bar=False)
        dev_rerank_scores[qid] = {did: float(s) for (did, _), s in zip(cands, preds)}
        if idx % 50 == 0 or idx == len(sf_dev_q):
            print(f"  dev reranked {idx}/{len(sf_dev_q)} ({time.perf_counter()-t_rr_dev:.1f}s)", flush=True)

    rerank_budget_sweep = []
    for cand_c in (10, 20, 40):
        hits = {}
        for q in sf_dev_q:
            qid = q["query_id"]
            subset = [did for did, _ in best_dev_fused[qid][:cand_c]]
            scored = [(did, dev_rerank_scores[qid][did]) for did in subset]
            scored.sort(key=lambda x: (-x[1], x[0]))
            hits[qid] = scored[:10]
        res = _eval_hits_dict(hits, sf_dev_qrels, sf_dev_q, [])
        rerank_budget_sweep.append(
            {
                "candidates": cand_c,
                "ndcg10": res["answerable"]["ndcg_at_k"]["10"],
                "hit1": res["answerable"]["hit_at_k"]["1"],
                "recall10": res["answerable"]["recall_at_k"]["10"],
                "mrr10": res["answerable"]["mrr"],
            }
        )

    best_rerank_c = max(rerank_budget_sweep, key=lambda r: r["ndcg10"])["candidates"]

    # =========================================================================
    # B. HELD-OUT TEST EVALUATION (beir_scifact/test, n=300)
    # =========================================================================
    bm25_def_idx = BM25Index(sf_doc_ids, sf_texts, k1=1.5, b=0.75)
    bm25_tun_idx = BM25Index(
        sf_doc_ids, sf_texts, k1=best_bm25_params[0], b=best_bm25_params[1]
    )

    test_bm25_def_hits, test_bm25_def_lats = {}, []
    test_bm25_tun_hits, test_bm25_tun_lats = {}, []
    test_dense_hits, test_dense_search_lats, test_dense_total_lats = {}, [], []
    test_rrf_def_hits, test_rrf_def_lats = {}, []
    test_rrf_tun_hits, test_rrf_tun_lats = {}, []

    for i, q in enumerate(sf_test_q):
        qid = q["query_id"]
        qtext = q["question"]

        t0 = time.perf_counter()
        test_bm25_def_hits[qid] = bm25_def_idx.search(qtext, top_k=100)
        test_bm25_def_lats.append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        test_bm25_tun_hits[qid] = bm25_tun_idx.search(qtext, top_k=100)
        test_bm25_tun_lats.append((time.perf_counter() - t0) * 1000.0)

        t0 = time.perf_counter()
        test_dense_hits[qid] = dense_search(sf_test_q_embs[i], sf_doc_embs, sf_doc_ids, top_k=100)
        d_ms = (time.perf_counter() - t0) * 1000.0
        test_dense_search_lats.append(d_ms)
        test_dense_total_lats.append(mean_embed_ms + d_ms)

        # CampusAI default RRF: unweighted k=60, pool=20
        t0 = time.perf_counter()
        test_rrf_def_hits[qid] = rrf_fuse(
            [test_dense_hits[qid][:20], test_bm25_def_hits[qid][:20]],
            k_rrf=60,
            top_k=40,
        )
        f_ms = (time.perf_counter() - t0) * 1000.0
        test_rrf_def_lats.append(
            mean_embed_ms + d_ms + test_bm25_def_lats[-1] + f_ms
        )

        # Dev-selected RRF
        t0 = time.perf_counter()
        test_rrf_tun_hits[qid] = rrf_fuse(
            [
                test_dense_hits[qid][: best_rrf_cfg["pool"]],
                test_bm25_tun_hits[qid][: best_rrf_cfg["pool"]],
            ],
            weights=[best_rrf_cfg["w_dense"], best_rrf_cfg["w_bm25"]],
            k_rrf=best_rrf_cfg["k_rrf"],
            top_k=40,
        )
        ft_ms = (time.perf_counter() - t0) * 1000.0
        test_rrf_tun_lats.append(
            mean_embed_ms + d_ms + test_bm25_tun_lats[-1] + ft_ms
        )

    # Real wall-clock reranker timing & quality on held-out test for C=20 and best_rerank_c.
    def eval_rerank_test(cand_hits: dict, cand_c: int, base_lats: list[float], name: str):
        hits = {}
        total_lats = []
        rerank_only_lats = []
        print(f"[M3] Timing test rerank {name} (C={cand_c}, n={len(sf_test_q)})...", flush=True)
        t_rr_test = time.perf_counter()
        for idx, q in enumerate(sf_test_q):
            qid = q["query_id"]
            cands = cand_hits[qid][:cand_c]
            pairs = [[q["question"], sf_text_by_id[did]] for did, _ in cands]
            t0 = time.perf_counter()
            preds = reranker.predict(pairs, batch_size=32, show_progress_bar=False)
            rr_ms = (time.perf_counter() - t0) * 1000.0
            scored = [(did, float(s)) for (did, _), s in zip(cands, preds)]
            scored.sort(key=lambda x: (-x[1], x[0]))
            hits[qid] = scored[:10]
            rerank_only_lats.append(rr_ms)
            total_lats.append(base_lats[idx] + rr_ms)
            if (idx + 1) % 100 == 0 or (idx + 1) == len(sf_test_q):
                print(f"  test {name} {idx+1}/{len(sf_test_q)} ({time.perf_counter()-t_rr_test:.1f}s)", flush=True)
        ev = _eval_hits_dict(hits, sf_test_qrels, sf_test_q, total_lats)
        return (
            _compact_summary(
                name,
                ev,
                {
                    "candidates": cand_c,
                    "rerank_only_ms": summarize_latency_ms(rerank_only_lats),
                },
            ),
            hits,
        )

    rr_c20_summary, rr_c20_hits = eval_rerank_test(
        test_rrf_def_hits, 20, test_rrf_def_lats, "hybrid_rerank_c20"
    )
    if best_rerank_c != 20:
        rr_tun_summary, rr_tun_hits = eval_rerank_test(
            test_rrf_tun_hits, best_rerank_c, test_rrf_tun_lats, f"hybrid_rerank_tun_c{best_rerank_c}"
        )
    else:
        rr_tun_summary, rr_tun_hits = eval_rerank_test(
            test_rrf_tun_hits, 20, test_rrf_tun_lats, "hybrid_rerank_tun_c20"
        )

    scifact_test_leaderboard = [
        _compact_summary(
            "bm25_default",
            _eval_hits_dict(test_bm25_def_hits, sf_test_qrels, sf_test_q, test_bm25_def_lats),
        ),
        _compact_summary(
            f"bm25_tuned({best_bm25_params[0]},{best_bm25_params[1]})",
            _eval_hits_dict(test_bm25_tun_hits, sf_test_qrels, sf_test_q, test_bm25_tun_lats),
        ),
        _compact_summary(
            "dense_minilm",
            _eval_hits_dict(test_dense_hits, sf_test_qrels, sf_test_q, test_dense_total_lats),
            {"search_only_ms": summarize_latency_ms(test_dense_search_lats)},
        ),
        _compact_summary(
            "hybrid_rrf_default",
            _eval_hits_dict(test_rrf_def_hits, sf_test_qrels, sf_test_q, test_rrf_def_lats),
        ),
        _compact_summary(
            "hybrid_rrf_tuned",
            _eval_hits_dict(test_rrf_tun_hits, sf_test_qrels, sf_test_q, test_rrf_tun_lats),
        ),
        rr_c20_summary,
        rr_tun_summary,
    ]

    # Collect concrete failure / win examples on SciFact test.
    examples = {
        "bm25_beats_dense": [],
        "dense_beats_bm25": [],
        "rerank_improved": [],
        "rerank_regressed": [],
    }
    for q in sf_test_q:
        qid = q["query_id"]
        rel = sf_test_qrels[qid]
        n_b = ndcg_at_k([d for d, _ in test_bm25_def_hits[qid]], rel, 10)
        n_d = ndcg_at_k([d for d, _ in test_dense_hits[qid]], rel, 10)
        n_h = ndcg_at_k([d for d, _ in test_rrf_tun_hits[qid]], rel, 10)
        n_r = ndcg_at_k([d for d, _ in rr_tun_hits[qid]], rel, 10)
        base = {
            "query_id": qid,
            "question": q["question"],
            "relevant_doc_ids": sorted(rel.keys()),
            "bm25_ndcg10": round(n_b, 4),
            "dense_ndcg10": round(n_d, 4),
            "hybrid_ndcg10": round(n_h, 4),
            "rerank_ndcg10": round(n_r, 4),
        }
        if n_b - n_d >= 0.5:
            examples["bm25_beats_dense"].append({**base, "delta": round(n_b - n_d, 4)})
        if n_d - n_b >= 0.5:
            examples["dense_beats_bm25"].append({**base, "delta": round(n_d - n_b, 4)})
        if n_r - n_h >= 0.3:
            examples["rerank_improved"].append({**base, "delta": round(n_r - n_h, 4)})
        if n_h - n_r >= 0.3:
            examples["rerank_regressed"].append({**base, "delta": round(n_r - n_h, 4)})

    for key in examples:
        examples[key] = sorted(examples[key], key=lambda x: -abs(x["delta"]))[:5]

    # =========================================================================
    # C. HELD-OUT DIAGNOSTIC CHECK (campus_synthetic/test, n_ans=30, n_unans=5)
    # =========================================================================
    syn_corpus, _, _ = load_dataset_split(SYNTHETIC_DIR, "dev")
    _, syn_test_q, syn_test_qrels = load_dataset_split(SYNTHETIC_DIR, "test")
    syn_ids = [d["doc_id"] for d in syn_corpus]
    syn_texts = [d["text"] for d in syn_corpus]
    syn_text_by_id = {d["doc_id"]: d["text"] for d in syn_corpus}
    syn_bm25 = BM25Index(syn_ids, syn_texts, k1=1.5, b=0.75)
    syn_doc_embs = embedder.encode(
        syn_texts, normalize_embeddings=True, show_progress_bar=False, convert_to_numpy=True
    ).astype(np.float32)
    syn_q_embs = embedder.encode(
        [q["question"] for q in syn_test_q],
        normalize_embeddings=True,
        show_progress_bar=False,
        convert_to_numpy=True,
    ).astype(np.float32)

    syn_bm25_hits, syn_dense_hits, syn_rrf_hits, syn_rerank_hits = {}, {}, {}, {}
    for i, q in enumerate(syn_test_q):
        qid = q["query_id"]
        b_h = syn_bm25.search(q["question"], top_k=20)
        d_h = dense_search(syn_q_embs[i], syn_doc_embs, syn_ids, top_k=20)
        h_h = rrf_fuse([d_h, b_h], k_rrf=60, top_k=20)
        pairs = [[q["question"], syn_text_by_id[did]] for did, _ in h_h[:10]]
        preds = reranker.predict(pairs, show_progress_bar=False)
        r_h = sorted(
            [(did, float(s)) for (did, _), s in zip(h_h[:10], preds)],
            key=lambda x: (-x[1], x[0]),
        )
        syn_bm25_hits[qid] = b_h[:10]
        syn_dense_hits[qid] = d_h[:10]
        syn_rrf_hits[qid] = h_h[:10]
        syn_rerank_hits[qid] = r_h

    syn_results = {}
    for name, hmap in [
        ("bm25_default", syn_bm25_hits),
        ("dense_minilm", syn_dense_hits),
        ("hybrid_rrf_default", syn_rrf_hits),
        ("hybrid_rerank_c10", syn_rerank_hits),
    ]:
        ev = _eval_hits_dict(hmap, syn_test_qrels, syn_test_q, [])
        syn_results[name] = {
            "answerable": ev["answerable"],
            "hard_negative_top1_error_rate": ev["hard_negative_top1_error_rate"],
            "paraphrase_ndcg10": ev["by_category"]["paraphrase"]["ndcg_at_k"]["10"],
            "exact_term_ndcg10": ev["by_category"]["exact_term"]["ndcg_at_k"]["10"],
            "table_ndcg10": ev["by_category"]["table"]["ndcg_at_k"]["10"],
            "multi_hop_recall5": ev["by_category"]["multi_hop"]["recall_at_k"]["5"],
        }

    # Generate Pareto SVG on SciFact test.
    pareto_points = [
        {
            "name": row["name"],
            "p95_ms": row["latency_ms"]["p95"],
            "ndcg10": row["ndcg_at_k"]["10"],
        }
        for row in scifact_test_leaderboard
    ]
    pareto_frontier = compute_pareto_frontier(pareto_points)
    out_dir.mkdir(parents=True, exist_ok=True)
    svg_path = out_dir / "pareto_scifact_test.svg"
    render_pareto_svg(
        points=pareto_points,
        title="BEIR SciFact Held-Out Test: Quality vs Latency Pareto Frontier",
        subtitle="n=300 queries, 5,183 abstracts | Local CPU (Apple M4), zero API cost | p95 includes query embedding",
        out_path=svg_path,
    )

    report = {
        "schema_version": 1,
        "milestone": "3-retrieval-and-ranking-optimization",
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {
            "python": sys.version,
            "platform": platform.platform(),
            "machine": platform.machine(),
            "hf_offline": os.environ.get("HF_HUB_OFFLINE"),
            "embed_model": EMBED_MODEL_NAME,
            "embed_revision": _cached_revision(EMBED_MODEL_NAME),
            "rerank_model": RERANK_MODEL_NAME,
            "rerank_revision": _cached_revision(RERANK_MODEL_NAME),
            "rerank_max_length": 256,
            "embed_load_ms": round(embed_load_ms, 1),
            "rerank_load_ms": round(rerank_load_ms, 1),
            "rss_start_mb": rss_start_mb,
            "rss_after_embed_mb": rss_after_embed_mb,
            "rss_after_rerank_mb": rss_after_rerank_mb,
            "peak_rss_mb": _peak_rss_mb(),
            "scifact_doc_encode_ms": round(sf_doc_enc_ms, 1),
            "scifact_doc_cache_hit": sf_doc_cached,
            "single_query_embed_ms": summarize_latency_ms(sf_test_embed_sample),
        },
        "tuning_protocol": (
            "All hyperparameter sweeps (BM25 k1/b, RRF k/pool/weight, chunk size/overlap, "
            "reranker candidate budget C) were run strictly on beir_scifact/dev (n=200). "
            "Selected configurations were evaluated once on held-out test splits."
        ),
        "dev_sweeps": {
            "bm25": bm25_sweep,
            "selected_bm25": best_bm25_params,
            "dense_minilm": dense_dev_summary,
            "rrf_top5": sorted(rrf_sweep, key=lambda r: -r["ndcg10"])[:5],
            "rrf_bottom3": sorted(rrf_sweep, key=lambda r: r["ndcg10"])[:3],
            "selected_rrf": best_rrf_cfg,
            "chunking": chunk_sweep,
            "rerank_budget": rerank_budget_sweep,
            "selected_rerank_c": best_rerank_c,
        },
        "scifact_test_leaderboard": scifact_test_leaderboard,
        "scifact_test_pareto_frontier": pareto_frontier,
        "scifact_test_examples": examples,
        "campus_synthetic_test_diagnostic": syn_results,
        "limitations": [
            "CPU-only inference inside sandbox (MPS unavailable); GPU/MPS latency would differ.",
            "In-memory exact numpy cosine and stdlib BM25 exclude PostgreSQL/pgvector network & index overhead (covered in Milestone 4).",
            "Only cached local MiniLM models evaluated; paid OpenAI embeddings intentionally skipped to avoid unauthorized API costs.",
            "Synthetic diagnostic suite (n_ans=30, 36 docs) has author_synthetic_unverified labels and is NOT production performance.",
        ],
    }
    json_path = out_dir / "retrieval_optimization_report.json"
    json_path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT_DIR)
    args = parser.parse_args()
    report = run_all(args.out_dir)

    print("=== SciFact Test Leaderboard (n=300) ===")
    for r in report["scifact_test_leaderboard"]:
        print(
            f"{r['name']:<26} Hit@5={r['hit_at_k']['5']:.4f} "
            f"Rec@5={r['recall_at_k']['5']:.4f} nDCG@10={r['ndcg_at_k']['10']:.4f} "
            f"MRR={r['mrr']:.4f} p50={r['latency_ms']['p50']:6.2f}ms "
            f"p95={r['latency_ms']['p95']:6.2f}ms qps={r['throughput_qps']}"
        )
    print("\n=== Dev Chunking Sweep ===")
    for c in report["dev_sweeps"]["chunking"]:
        print(
            f"{c['config']:<15} chunks={c['chunk_count_full']:<5} "
            f"bm25_full={c['bm25_ndcg10_full']:.4f} dense_sub1k={c['dense_ndcg10_sub1k']:.4f}"
        )
    print("\n=== Dev Rerank Budget Sweep ===")
    for c in report["dev_sweeps"]["rerank_budget"]:
        print(
            f"C={c['candidates']:<3} nDCG@10={c['ndcg10']:.4f} "
            f"Hit@1={c['hit1']:.4f} MRR={c['mrr10']:.4f}"
        )
    print(f"\nPeak RSS: {report['environment']['peak_rss_mb']} MB")
    print("Pareto optimal:", [p["name"] for p in report["scifact_test_pareto_frontier"]])


if __name__ == "__main__":
    main()
