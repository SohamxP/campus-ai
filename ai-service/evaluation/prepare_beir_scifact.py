"""Prepare BEIR SciFact retrieval benchmark with deterministic dev/test splits.

Provenance:
- Original dataset: SciFact (Wadden et al., EMNLP 2020, CC BY-NC 4.0)
- Benchmark packaging: BEIR (Thakur et al., NeurIPS Datasets 2021)
- Raw archive is NOT committed to git; pass --download or place scifact.zip at
  benchmarks/datasets/raw/scifact.zip.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path, PurePosixPath
import random
import urllib.request
import zipfile


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_ZIP = REPO_ROOT / "benchmarks" / "datasets" / "raw" / "scifact.zip"
DEFAULT_OUT = REPO_ROOT / "benchmarks" / "datasets" / "beir_scifact"
SCIFACT_URL = "https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip"
EXPECTED_SHA256 = "536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165"
DEFAULT_DEV_SIZE = 200
DEFAULT_SEED = 20261221


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_read_zip_text(zf: zipfile.ZipFile, member: str) -> str:
    posix = PurePosixPath(member)
    if posix.is_absolute() or ".." in posix.parts:
        raise ValueError(f"Unsafe zip member path: {member}")
    return zf.read(member).decode("utf-8")


def _parse_qrels(text: str) -> dict[str, dict[str, int]]:
    qrels: dict[str, dict[str, int]] = defaultdict(dict)
    reader = csv.DictReader(text.splitlines(), delimiter="\t")
    for row in reader:
        qid = row["query-id"]
        did = row["corpus-id"]
        score = int(row["score"])
        if score > 0:
            qrels[qid][did] = score
    return dict(qrels)


def _stratified_sample_qids(
    qrels: dict[str, dict[str, int]],
    sample_size: int,
    seed: int,
) -> list[str]:
    rng = random.Random(seed)
    single = sorted(qid for qid, rels in qrels.items() if len(rels) == 1)
    multi = sorted(qid for qid, rels in qrels.items() if len(rels) > 1)
    total = len(single) + len(multi)
    if sample_size >= total:
        return sorted(qrels.keys())

    multi_target = round(sample_size * (len(multi) / total))
    multi_target = min(max(multi_target, 0), len(multi))
    single_target = sample_size - multi_target

    chosen_multi = rng.sample(multi, multi_target)
    chosen_single = rng.sample(single, single_target)
    return sorted(chosen_single + chosen_multi, key=lambda x: (len(x), x))


def prepare(
    zip_path: Path = DEFAULT_ZIP,
    out_dir: Path = DEFAULT_OUT,
    dev_size: int = DEFAULT_DEV_SIZE,
    seed: int = DEFAULT_SEED,
    download: bool = False,
) -> dict:
    if not zip_path.exists():
        if not download:
            raise FileNotFoundError(
                f"Missing {zip_path}. Re-run with --download to fetch BEIR SciFact."
            )
        zip_path.parent.mkdir(parents=True, exist_ok=True)
        urllib.request.urlretrieve(SCIFACT_URL, zip_path)

    actual_sha = sha256_file(zip_path)
    if actual_sha != EXPECTED_SHA256:
        raise ValueError(
            f"SHA-256 mismatch for {zip_path}: got {actual_sha}, expected {EXPECTED_SHA256}"
        )

    with zipfile.ZipFile(zip_path) as zf:
        corpus_raw = _safe_read_zip_text(zf, "scifact/corpus.jsonl")
        queries_raw = _safe_read_zip_text(zf, "scifact/queries.jsonl")
        train_qrels = _parse_qrels(_safe_read_zip_text(zf, "scifact/qrels/train.tsv"))
        test_qrels = _parse_qrels(_safe_read_zip_text(zf, "scifact/qrels/test.tsv"))

    queries_by_id = {}
    for line in queries_raw.splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        queries_by_id[str(item["_id"])] = item["text"]

    corpus_ids = set()
    out_dir.mkdir(parents=True, exist_ok=True)
    corpus_out = out_dir / "corpus.jsonl"
    with corpus_out.open("w", encoding="utf-8") as cf:
        for line in corpus_raw.splitlines():
            if not line.strip():
                continue
            item = json.loads(line)
            doc_id = str(item["_id"])
            corpus_ids.add(doc_id)
            title = (item.get("title") or "").strip()
            body = (item.get("text") or "").strip()
            combined = f"{title}\n\n{body}".strip() if title else body
            record = {
                "doc_id": doc_id,
                "course_id": "beir-scifact",
                "title": title,
                "text": combined,
                "metadata": item.get("metadata", {}),
            }
            cf.write(json.dumps(record, ensure_ascii=False) + "\n")

    test_qids = sorted(test_qrels.keys(), key=lambda x: (len(x), x))
    train_only_qrels = {
        qid: rels for qid, rels in train_qrels.items() if qid not in test_qrels
    }
    dev_qids = _stratified_sample_qids(train_only_qrels, dev_size, seed)

    assert set(dev_qids).isdisjoint(test_qids), "Dev/test query overlap detected"

    def write_split(split_name: str, qids: list[str], source_qrels: dict[str, dict[str, int]]):
        q_path = out_dir / f"queries_{split_name}.jsonl"
        r_path = out_dir / f"qrels_{split_name}.json"
        split_qrels: dict[str, dict[str, int]] = {}
        multi_rel = 0
        with q_path.open("w", encoding="utf-8") as qf:
            for qid in qids:
                rels = source_qrels[qid]
                for did in rels:
                    if did not in corpus_ids:
                        raise ValueError(f"Qrel doc {did} missing from corpus")
                if len(rels) > 1:
                    multi_rel += 1
                split_qrels[qid] = rels
                qf.write(
                    json.dumps(
                        {
                            "query_id": qid,
                            "question": queries_by_id[qid],
                            "category": "multi_passage" if len(rels) > 1 else "single_passage",
                            "label_source": "beir_scifact_human_annotated",
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        r_path.write_text(json.dumps(split_qrels, indent=2) + "\n", encoding="utf-8")
        return {
            "query_count": len(qids),
            "multi_relevant_queries": multi_rel,
            "total_qrel_pairs": sum(len(v) for v in split_qrels.values()),
        }

    dev_stats = write_split("dev", dev_qids, train_only_qrels)
    test_stats = write_split("test", test_qids, test_qrels)

    manifest = {
        "schema_version": 1,
        "dataset": "beir_scifact",
        "prepared_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_url": SCIFACT_URL,
        "archive_sha256": actual_sha,
        "license": "CC BY-NC 4.0 (original SciFact); BEIR packaging",
        "citation": "Wadden et al. (EMNLP 2020), Thakur et al. (NeurIPS 2021)",
        "seed": seed,
        "corpus_doc_count": len(corpus_ids),
        "full_train_query_pool": len(train_only_qrels),
        "splits": {
            "dev": dev_stats,
            "test": test_stats,
        },
        "dev_test_overlap": 0,
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--zip-path", type=Path, default=DEFAULT_ZIP)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--dev-size", type=int, default=DEFAULT_DEV_SIZE)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()

    manifest = prepare(
        zip_path=args.zip_path,
        out_dir=args.out_dir,
        dev_size=args.dev_size,
        seed=args.seed,
        download=args.download,
    )
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
