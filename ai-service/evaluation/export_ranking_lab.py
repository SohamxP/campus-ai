"""Export the public lab fixture. From ai-service run .venv/bin/python -m evaluation.export_ranking_lab."""
import json
import os
from pathlib import Path

os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", TOKENIZERS_PARALLELISM="false")

import torch
from sentence_transformers import CrossEncoder, SentenceTransformer

from evaluation.retrieval_components import rrf_fuse
from evaluation.run_benchmark import BM25Index, load_dataset_split

ROOT = Path(__file__).resolve().parents[2]
BENCH = ROOT / "benchmarks"
OUTPUT = ROOT / "apps/web/public/lab/retrieval.json"
QUERY_IDS = ["syn-par-02", "syn-par-08", "syn-ex-02", "syn-mp-02"]


def main():
    torch.set_num_threads(2)
    report = json.loads((BENCH / "eval_m3/retrieval_optimization_report.json").read_text())
    env = report["environment"]
    encoder = SentenceTransformer(env["embed_model"], revision=env["embed_revision"],
                                 device="cpu", local_files_only=True)
    reranker = CrossEncoder(env["rerank_model"], revision=env["rerank_revision"],
                            device="cpu", local_files_only=True, max_length=env["rerank_max_length"])
    docs, queries, qrels = load_dataset_split(BENCH / "datasets/campus_synthetic", "test")
    ids = [doc["doc_id"] for doc in docs]
    passages = {doc["doc_id"]: doc["text"] for doc in docs}
    texts = [passages[i] for i in ids]
    embeddings = encoder.encode(texts, normalize_embeddings=True, batch_size=8)
    lexical = BM25Index(ids, texts)
    config = report["dev_sweeps"]["selected_rrf"]
    tuned = BM25Index(ids, texts, *report["dev_sweeps"]["selected_bm25"])
    examples = []
    for qid in QUERY_IDS:
        query = next(q for q in queries if q["query_id"] == qid)
        question = query["question"]
        vector = encoder.encode(question, normalize_embeddings=True)
        dense = sorted(zip(ids, embeddings @ vector), key=lambda hit: (-hit[1], hit[0]))
        bm25 = lexical.search(question, top_k=20)
        fused = rrf_fuse([dense[:20], bm25], top_k=20)
        pool = config["pool"]
        weighted = rrf_fuse([dense[:pool], tuned.search(question, pool)],
                            [config["w_dense"], config["w_bm25"]], config["k_rrf"])
        candidates = fused[:10]
        scores = reranker.predict([(question, passages[i]) for i, _ in candidates], batch_size=8)
        rescored = sorted(zip([i for i, _ in candidates], scores), key=lambda hit: (-hit[1], hit[0]))
        methods = dict(bm25=bm25, dense=dense, rrf=fused, weighted=weighted, rerank=rescored)
        examples.append(dict(query=query, relevance=qrels[qid], ranks={
            name: [doc_id for doc_id, _ in hits[:10]] for name, hits in methods.items()
        }))

    data = dict(examples=examples, passages={d["doc_id"]: dict(title=d["title"], text=d["text"])
                                            for d in docs},
                leaderboard=report["scifact_test_leaderboard"], cases=report["scifact_test_examples"])
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    main()
