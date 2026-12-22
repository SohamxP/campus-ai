# CampusAI Retrieval Evaluation Dataset Card

## Overview

Milestone 2 combines **two complementary evaluation suites** totaling **570 labeled queries** (235 dev / 335 test), strictly separating tuning (`dev`) from held-out evaluation (`test`):

| Dataset | Corpus Docs | Dev Queries | Test Queries | Total | Committed in Git? | Label Source |
| --- | ---: | ---: | ---: | ---: | --- | --- |
| `beir_scifact` | 5,183 | 200 | 300 | 500 | Script + SHA-256 only (gitignored raw data) | Human-annotated (Wadden et al., 2020) |
| `campus_synthetic` | 36 | 35 | 35 | 70 | Yes (CC0 original content) | Author-written synthetic (`author_synthetic_unverified`) |
| **Total** | **5,219** | **235** | **335** | **570** | — | — |

## 1. BEIR SciFact (`beir_scifact`)

- **Provenance**: Wadden et al., *Fact or Fiction: Verifying Scientific Claims* (EMNLP 2020), repackaged in BEIR (Thakur et al., NeurIPS Datasets 2021).
- **Source URL**: `https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip`
- **Archive SHA-256**: `536e14446a0ba56ed1398ab1055f39fe852686ecad24a6306c80c490fa8e0165`
- **License**: CC BY-NC 4.0 (original SciFact; non-commercial research). Raw archive and extracted third-party text are **excluded from git** and fetched reproducibly via `ai-service/evaluation/prepare_beir_scifact.py`.
- **Splits**:
  - `test`: All 300 official BEIR held-out test queries (never used for tuning).
  - `dev`: 200 queries deterministically sampled (seed `20261221`) from the 809-query train pool, stratified by single- vs multi-relevant passage count. Overlap with `test` is asserted to be `0`.
- **Relevance Scale**: Binary human-annotated claim-to-abstract judgments (`score = 1`).
- **Role**: Non-circular, externally curated benchmark measuring real-world dense/lexical/hybrid/reranker generalization on scientific prose.

## 2. CampusAI Synthetic Academic Suite (`campus_synthetic`)

- **Provenance**: Original synthetic content authored for CampusAI across 4 synthetic courses (`cs101-systems`, `cs220-ml`, `cs310-databases`, `cs405-security`). Contains **zero** private course materials, credentials, or student data.
- **License**: CC0-1.0.
- **Archetypes** (10 queries each; stratified 5 `dev` / 5 `test`):
  1. `multi_passage`: 2–3 relevant passages with graded relevance (`2` primary, `1` supporting).
  2. `hard_negative`: sibling-topic distractors with high lexical overlap; explicit `hard_negatives` doc IDs recorded to measure top-1 confusion rate.
  3. `paraphrase`: semantic intent phrased with minimal exact-term overlap.
  4. `exact_term`: identifiers, error codes, flags, and formulas (e.g., `SQLSTATE 40P01`, `ECONNRESET`, `synchronous_commit = off`).
  5. `table`: facts encoded inside Markdown comparison/parameter tables.
  6. `multi_hop`: questions requiring synthesis across 2 distinct passages.
  7. `unanswerable`: out-of-scope or missing facts (`qrels = {}`); excluded from ranking denominators and tracked separately.
- **Label Methodology**: Author-written synthetic labels (`author_synthetic_unverified`). **Not independently human-verified** and not generated using retriever outputs (avoiding circular evaluation).
- **Role**: Offline CI-runnable diagnostic slice targeting CampusAI-specific failure modes absent from SciFact.

## Metric Definitions (`ai-service/evaluation/metrics.py`)

All ranking metrics deduplicate doc IDs while preserving first occurrence:

- **`Hit@k`**: `1` if any positive relevant document appears in top `k`, else `0`.
- **`Recall@k`**: fraction of all unique positive relevant documents retrieved in top `k`.
- **`MRR@10`**: `1 / rank` of the first positive relevant document within top 10 (`0.0` if absent).
- **`nDCG@k`**: `DCG@k / IDCG@k` with gain `2^rel - 1` and discount `log2(rank + 1)`.
- **Unanswerable queries**: Excluded from `Hit@k`, `Recall@k`, `MRR`, and `nDCG@k` denominators; reported with count and top-1 score summary for abstention calibration.
- **Hard-negative top-1 error rate**: Fraction of `hard_negative` queries where a designated distractor ranks #1.
- **Latency percentiles**: `mean`, `p50`, `p95`, `p99`, `max` in milliseconds via linear interpolation.

## Limitations

1. **SciFact domain gap**: Short scientific abstracts (~200–300 words) do not model multi-page academic PDFs, slide decks, equations, or scanned OCR noise.
2. **Synthetic corpus scale**: `campus_synthetic` has only 36 passages; high ranking scores on it reflect targeted diagnostic behavior, **never production performance**.
3. **Unverified synthetic labels**: Synthetic qrels were written by a single author without inter-annotator agreement checks.
4. **No live PostgreSQL/pgvector latency**: Milestone 2 baseline harness runs in-memory stdlib Okapi BM25; DB-backed retrieval and vector index latency are measured in Milestones 3–4.

## Reproduction

```sh
# 1. Rebuild self-contained synthetic suite
ai-service/.venv/bin/python ai-service/evaluation/build_synthetic_dataset.py

# 2. Download (optional if archive already present) & prepare BEIR SciFact
ai-service/.venv/bin/python ai-service/evaluation/prepare_beir_scifact.py --download

# 3. Run baseline BM25 harness on both dev and test splits
cd ai-service && .venv/bin/python -m evaluation.run_benchmark --dataset-dir ../benchmarks/datasets/campus_synthetic --split dev --output-json ../benchmarks/eval_m2/bm25_synthetic_dev.json
cd ai-service && .venv/bin/python -m evaluation.run_benchmark --dataset-dir ../benchmarks/datasets/campus_synthetic --split test --output-json ../benchmarks/eval_m2/bm25_synthetic_test.json
cd ai-service && .venv/bin/python -m evaluation.run_benchmark --dataset-dir ../benchmarks/datasets/beir_scifact --split dev --output-json ../benchmarks/eval_m2/bm25_scifact_dev.json
cd ai-service && .venv/bin/python -m evaluation.run_benchmark --dataset-dir ../benchmarks/datasets/beir_scifact --split test --output-json ../benchmarks/eval_m2/bm25_scifact_test.json
```
