# Retrieval Optimization

The current retrieval design combines relaxed keyword search, vector search and weighted reciprocal rank fusion. Compact reranking uses ten candidates for up to five requested results; larger requests retain the legacy budget. Query embeddings are cached in-process, scoped by user, course and model. Connection pooling limits per-process database connections.

Topic normalization uses course-specific canonical labels and preserves unknown labels when uncertain. No existing embeddings or study history are rewritten.

See the [benchmark protocol](README.md) and [verified measurements](../../../docs/release-verification.md). Small local experiments do not establish production latency or generalization.
