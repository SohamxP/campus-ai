import numpy as np
from pgvector.psycopg import register_vector

from app.core_config import settings
from app.db.database import get_connection
from app.observability import count_event, stage


def _serialize_row(row):
    return {
        "chunk_id": str(row[0]),
        "document_id": str(row[1]),
        "filename": row[2],
        "page_number": row[3],
        "chunk_index": row[4],
        "content": row[5],
        "score": float(row[6]),
    }


def retrieve_vector_chunks(
    course_id: str,
    query_embedding: list[float],
    limit: int = 5,
):
    embedding_vector = np.array(query_embedding, dtype=np.float32)

    with get_connection() as conn:
        register_vector(conn)

        if settings.lifecycle_enabled:
            from app.db.lifecycle import get_active_index_version

            active = get_active_index_version(conn)
            if active is None:
                return []
            if len(embedding_vector) != active["dimensions"]:
                raise ValueError(
                    f"Query embedding dimension mismatch: got {len(embedding_vector)}, "
                    f"expected {active['dimensions']}"
                )
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT
                        dc.id,
                        dc.document_id,
                        d.filename,
                        dc.page_number,
                        dc.chunk_index,
                        dc.content,
                        1 - (dc.embedding <=> %s) AS score
                    FROM document_chunks dc
                    JOIN documents d
                        ON d.id = dc.document_id AND d.course_id = dc.course_id
                    WHERE dc.course_id = %s
                      AND d.deleted_at IS NULL
                      AND d.status = 'ready'
                      AND dc.document_version_id = d.active_version_id
                      AND dc.index_version_id = %s
                      AND dc.embedding IS NOT NULL
                    ORDER BY dc.embedding <=> %s
                    LIMIT %s
                    """,
                    (
                        embedding_vector,
                        course_id,
                        active["id"],
                        embedding_vector,
                        limit,
                    ),
                )
                rows = cur.fetchall()
            return [_serialize_row(row) for row in rows]

        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    dc.id,
                    dc.document_id,
                    d.filename,
                    dc.page_number,
                    dc.chunk_index,
                    dc.content,
                    1 - (dc.embedding <=> %s) AS score
                FROM document_chunks dc
                JOIN documents d
                    ON d.id = dc.document_id AND d.course_id = dc.course_id
                WHERE dc.course_id = %s
                  AND d.status = 'ready'
                  AND dc.embedding IS NOT NULL
                ORDER BY dc.embedding <=> %s
                LIMIT %s
                """,
                (
                    embedding_vector,
                    course_id,
                    embedding_vector,
                    limit,
                ),
            )

            rows = cur.fetchall()

    return [_serialize_row(row) for row in rows]


def retrieve_keyword_chunks(
    course_id: str,
    question: str,
    limit: int = 5,
    *,
    relaxed: bool = True,
):
    # Convert natural-language text to normalized lexemes before relaxing AND to OR.
    # Never interpret user punctuation as tsquery operators. Both SQL fragments are constants.
    query_expression = (
        "replace(plainto_tsquery('english', %s)::text, ' & ', ' | ')::tsquery"
        if relaxed else "websearch_to_tsquery('english', %s)"
    )
    rank_expression = "ts_rank" if relaxed else "ts_rank_cd"

    with get_connection() as conn:
        if settings.lifecycle_enabled:
            from app.db.lifecycle import get_active_index_version

            active = get_active_index_version(conn)
            if active is None:
                return []
            with conn.cursor() as cur:
                cur.execute(
                    f"""
                    WITH search AS (SELECT {query_expression} AS query)
                    SELECT
                        dc.id,
                        dc.document_id,
                        d.filename,
                        dc.page_number,
                        dc.chunk_index,
                        dc.content,
                        {rank_expression}(to_tsvector('english', dc.content), search.query) AS score
                    FROM document_chunks dc
                    JOIN documents d
                        ON d.id = dc.document_id AND d.course_id = dc.course_id
                    CROSS JOIN search
                    WHERE dc.course_id = %s
                      AND d.deleted_at IS NULL
                      AND d.status = 'ready'
                      AND dc.document_version_id = d.active_version_id
                      AND dc.index_version_id = %s
                      AND numnode(search.query) > 0
                      AND to_tsvector('english', dc.content) @@ search.query
                    ORDER BY score DESC, dc.id
                    LIMIT %s
                    """,
                    (question, course_id, active["id"], limit),
                )
                rows = cur.fetchall()
            return [_serialize_row(row) for row in rows]

        with conn.cursor() as cur:
            cur.execute(
                f"""
                WITH search AS (SELECT {query_expression} AS query)
                SELECT
                    dc.id,
                    dc.document_id,
                    d.filename,
                    dc.page_number,
                    dc.chunk_index,
                    dc.content,
                    {rank_expression}(to_tsvector('english', dc.content), search.query) AS score
                FROM document_chunks dc
                JOIN documents d ON d.id = dc.document_id AND d.course_id = dc.course_id
                CROSS JOIN search
                WHERE dc.course_id = %s
                  AND d.status = 'ready'
                  AND numnode(search.query) > 0
                  AND to_tsvector('english', dc.content) @@ search.query
                ORDER BY score DESC, dc.id
                LIMIT %s
                """,
                (question, course_id, limit),
            )
            rows = cur.fetchall()

    return [_serialize_row(row) for row in rows]


def reciprocal_rank_fusion(
    vector_results: list[dict],
    keyword_results: list[dict],
    limit: int = 5,
    k: int = 60,
    keyword_weight: float = 1.0,
):
    fused = {}

    for rank, result in enumerate(vector_results, start=1):
        chunk_id = result["chunk_id"]

        if chunk_id not in fused:
            fused[chunk_id] = {
                **result,
                "rrf_score": 0.0,
                "vector_rank": None,
                "keyword_rank": None,
            }

        fused[chunk_id]["rrf_score"] += 1 / (k + rank)
        fused[chunk_id]["vector_rank"] = rank

    for rank, result in enumerate(keyword_results, start=1):
        chunk_id = result["chunk_id"]

        if chunk_id not in fused:
            fused[chunk_id] = {
                **result,
                "rrf_score": 0.0,
                "vector_rank": None,
                "keyword_rank": None,
            }

        fused[chunk_id]["rrf_score"] += keyword_weight / (k + rank)
        fused[chunk_id]["keyword_rank"] = rank

    ranked = sorted(
        fused.values(),
        key=lambda item: item["rrf_score"],
        reverse=True,
    )

    return ranked[:limit]


def retrieve_hybrid_chunks(
    course_id: str,
    question: str,
    query_embedding: list[float],
    limit: int = 5,
    *,
    relaxed_keyword: bool = True,
):
    candidate_limit = max(limit * 2, 20)

    with stage("vector_search"):
        vector_results = retrieve_vector_chunks(
            course_id=course_id, query_embedding=query_embedding, limit=candidate_limit,
        )

    with stage("keyword_search"):
        keyword_results = retrieve_keyword_chunks(
            course_id=course_id, question=question, limit=candidate_limit, relaxed=relaxed_keyword,
        )

    return reciprocal_rank_fusion(
        vector_results=vector_results,
        keyword_results=keyword_results,
        limit=limit,
        # Broad keyword matching is noisier; let semantic matches lead.
        k=10 if relaxed_keyword else 60,
        keyword_weight=0.15 if relaxed_keyword else 1.0,
    )


# Backward-compatible alias for existing code.
def retrieve_similar_chunks(
    course_id: str,
    query_embedding: list[float],
    limit: int = 5,
):
    return retrieve_vector_chunks(
        course_id=course_id,
        query_embedding=query_embedding,
        limit=limit,
    )


def retrieve_reranked_chunks(
    course_id: str,
    question: str,
    query_embedding: list[float],
    limit: int = 5,
    *,
    relaxed_keyword: bool = True,
    candidate_limit: int | None = None,
):
    if candidate_limit is None:
        candidate_limit = 10 if settings.compact_reranking and relaxed_keyword and limit <= 5 else max(limit * 4, 20)
    candidate_limit = max(limit, candidate_limit)

    candidates = retrieve_hybrid_chunks(
        course_id=course_id,
        question=question,
        query_embedding=query_embedding,
        limit=candidate_limit,
        relaxed_keyword=relaxed_keyword,
    )

    try:
        with stage("reranking"):
            from app.services.reranker_service import rerank_chunks
            return rerank_chunks(question=question, chunks=candidates, limit=limit)
    except (RuntimeError, OSError, ValueError, ImportError):
        # Retrieval errors are outside this block and must propagate.
        count_event("reranker_fallback")
        return candidates[:limit]
