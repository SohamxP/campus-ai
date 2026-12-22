export const repository = 'https://github.com/SohamxP/campus-ai'
export const source = repository + '/blob/2698782/'
export const evidence = {
  retrieval: [
    ["Original report", "benchmarks/eval_m3/retrieval_optimization_report.json"],
    ["Evaluation script", "ai-service/evaluation/optimize_retrieval.py"],
    ["Dataset card", "benchmarks/datasets/DATASET_CARD.md"],
    ["Replay script", "ai-service/evaluation/export_ranking_lab.py"],
  ],
  vectors: [
    ["Semantic report (eval_m4_semantic)", "benchmarks/eval_m4_semantic/pgvector_semantic_report.json"],
    ["Synthetic stress report (eval_m4)", "benchmarks/eval_m4/pgvector_scaling_report.json"],
    ["Semantic benchmark script", "ai-service/evaluation/benchmark_pgvector_semantic.py"],
    ["Synthetic benchmark script", "ai-service/evaluation/benchmark_pgvector.py"],
    ["AI schema DDL", "ai-service/sql/001_ai_schema.sql"],
  ],
  ingestion: [
    ["Queue report (eval_m5)", "benchmarks/eval_m5/durable_queue_report.json"],
    ["Queue schema (002)", "ai-service/sql/002_ingestion_queue.sql"],
    ["Lifecycle schema (003)", "ai-service/sql/003_document_lifecycle.sql"],
    ["Queue–lifecycle link (004)", "ai-service/sql/004_queue_lifecycle_link.sql"],
    ["Queue implementation", "ai-service/app/worker/queue.py"],
    ["Lifecycle implementation", "ai-service/app/db/lifecycle.py"],
    ["Worker runner", "ai-service/app/worker/runner.py"],
    ["Queue benchmark script", "ai-service/evaluation/benchmark_queue.py"],
  ],
  reliability: [
    ["Retrieval saturation (eval_m8b)", "benchmarks/eval_m8b/retrieval_saturation_report.json"],
    ["Pooled + per-user run (eval_m8b_pooled)", "benchmarks/eval_m8b_pooled/retrieval_saturation_report.json"],
    ["Health/root baseline (eval_m8)", "benchmarks/eval_m8/load_and_reliability_report.json"],
    ["RLS & runtime role DDL (005)", "ai-service/sql/005_rls_and_runtime_reliability.sql"],
    ["Cache epoch DDL (006)", "ai-service/sql/006_cache_epochs.sql"],
    ["Connection pool module", "ai-service/app/db/database.py"],
    ["Saturation benchmark script", "ai-service/evaluation/benchmark_retrieval_saturation.py"],
  ],
  architecture: [
    ["Migration & rollout guide", "docs/MIGRATION_AND_ROLLOUT.md"],
    ["Human review protocol", "docs/HUMAN_REVIEW_PROTOCOL.md"],
    ["Dataset card", "benchmarks/datasets/DATASET_CARD.md"],
  ],
} as const
