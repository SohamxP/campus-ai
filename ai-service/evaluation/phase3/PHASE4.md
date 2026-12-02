# Phase 4A: retrieval and topic normalization

Phase 3 found that full-text search was returning no results on the natural-language synthetic questions. The original websearch_to_tsquery requires all ordinary terms to match. The new search uses plainto_tsquery to safely normalize text, then ORs the resulting lexemes; ts_rank orders partial matches. Empty/stopword-only queries yield no hits. Existing course filters and the GIN expression remain unchanged. RRF uses k=10 and a conservative 0.15 lexical weight for the relaxed search so broad matches do not dominate semantic retrieval. These weights are provisional, not learned from a held-out dataset.

The runner now measures old strict keyword, legacy hybrid and legacy reranker alongside the new methods in the same process, with matching embedding and reranking model revisions. It also measures a 10-candidate reranker experiment without changing the production candidate budget. CI rejects a reduction in Recall@5 for hybrid or reranked retrieval relative to legacy, or no improvement in standalone keyword recall. A small dataset is not enough to prove generalization. Latency is reported rather than gated because runner variance is significant.

Quiz-topic normalization now uses canonical labels supplied for the course instead of subject-specific rules. Exact normalized labels require zero embeddings; remaining distinct labels and candidates share batches of at most 64. Confidence and ambiguity thresholds preserve unknown topics rather than assigning every question to an unrelated canonical label. If optional embedding normalization fails, original labels remain; no stored mastery history is rewritten. No cross-user cache or external API provider/model change is made. Dynamic discovery of canonical topics for empty courses is a separate future task.

Production index audit found existing GIN full-text and HNSW cosine indexes. No schema migration or production DB changes. Course-filter index and pooling decisions require representative EXPLAIN/load measurements before rollout. Phase 4A does not claim a production latency reduction or change default reranker candidate counts.

## Phase 4B

Use 10 reranking candidates for up to five requested results, with legacy budget retained for larger requests or COMPACT_RERANKING=false. The same-run benchmark explicitly retains the 20-candidate reference and gates compact Recall@5. The previous controlled run measured 199.9 ms vs 109.3 ms median and 100% Recall@5 for both; this is not a claim about production or larger courses.

Authenticated query embeddings are cached in-process only, scoped by user/course/provider/model/dimension and exact query digest. Default 128 entries, 600-second TTL; set QUERY_EMBEDDING_CACHE_SIZE=0 to disable. No raw query text or answers are retained in the cache, no persistence, no cross-course sharing, and simultaneous misses may duplicate work. Existing document embeddings are untouched.

Use psycopg-pool 3.3.3 with lazy startup, zero minimum, four maximum connections per process, bounded queue, timeout, disabled automatic prepared statements for transaction-mode poolers, and shutdown cleanup. DB_POOL_ENABLED=false rolls back to direct connections. CI tests reuse, commit/rollback and compares local SELECT 1 connection overhead. Live Supabase/Render latency is unmeasured.

Uncurated courses learn canonical topic labels from saved grounded quiz/flashcard topics, ranked by frequency and capped at 64. Explicit curated topics take precedence. This is incremental discovery, not independent full-document topic extraction or an AI-generated syllabus. No migration, new paid service or additional generation request is needed. Existing mastery and saved content are untouched.
