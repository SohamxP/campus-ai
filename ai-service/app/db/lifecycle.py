"""Document versioning, deletion propagation, resumable backfill & atomic index switch."""

from __future__ import annotations

from typing import Callable, Sequence

import numpy as np
from pgvector.psycopg import register_vector
import psycopg

from app.worker.queue import compute_chunk_sha256


def register_index_version(
    conn: psycopg.Connection,
    name: str,
    embedding_model: str,
    embedding_revision: str,
    dimensions: int,
    activate: bool = False,
) -> dict:
    with conn.cursor() as cur:
        if activate:
            cur.execute(
                """
                UPDATE index_versions
                SET is_active = false, status = 'retired'
                WHERE is_active = true
                """
            )
        cur.execute(
            """
            INSERT INTO index_versions (
                name, embedding_model, embedding_revision, dimensions,
                status, is_active, activated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, CASE WHEN %s THEN now() ELSE NULL END)
            RETURNING id, name, embedding_model, embedding_revision, dimensions, status, is_active
            """,
            (
                name,
                embedding_model,
                embedding_revision,
                dimensions,
                "active" if activate else "building",
                activate,
                activate,
            ),
        )
        row = cur.fetchone()
    conn.commit()
    return {
        "id": str(row[0]),
        "name": row[1],
        "embedding_model": row[2],
        "embedding_revision": row[3],
        "dimensions": int(row[4]),
        "status": row[5],
        "is_active": bool(row[6]),
    }


def get_active_index_version(conn: psycopg.Connection) -> dict | None:
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, name, embedding_model, embedding_revision, dimensions, status
            FROM index_versions
            WHERE is_active = true
            """
        )
        row = cur.fetchone()
    if row is None:
        return None
    return {
        "id": str(row[0]),
        "name": row[1],
        "embedding_model": row[2],
        "embedding_revision": row[3],
        "dimensions": int(row[4]),
        "status": row[5],
    }


def create_staging_version(
    conn: psycopg.Connection,
    document_id: str,
    content_sha256: str,
) -> dict:
    """Allocate the next monotonic version number while rejecting deleted docs."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT status, deleted_at FROM documents WHERE id = %s FOR UPDATE",
            (document_id,),
        )
        doc_row = cur.fetchone()
        if doc_row is None:
            conn.rollback()
            raise ValueError(f"Document {document_id} not found")
        if doc_row[0] == "deleted" or doc_row[1] is not None:
            conn.rollback()
            raise ValueError(f"Document {document_id} is deleted")

        cur.execute(
            """
            SELECT COALESCE(max(version_number), 0) + 1
            FROM document_versions
            WHERE document_id = %s
            """,
            (document_id,),
        )
        next_ver = int(cur.fetchone()[0])

        cur.execute(
            """
            INSERT INTO document_versions (document_id, version_number, content_sha256, status)
            VALUES (%s, %s, %s, 'staging')
            RETURNING id, version_number, status
            """,
            (document_id, next_ver, content_sha256),
        )
        row = cur.fetchone()
    conn.commit()
    return {
        "id": str(row[0]),
        "document_id": document_id,
        "version_number": int(row[1]),
        "status": row[2],
    }


def publish_version_chunks(
    conn: psycopg.Connection,
    document_id: str,
    version_id: str,
    index_version_id: str,
    chunks: Sequence[dict],
    page_count: int,
) -> bool:
    """Atomically write versioned chunks and flip active_version_id.

    Returns False (and drops staged data) if the document was deleted during
    ingestion. Raises ValueError if embedding dimensions do not match index metadata.
    """
    register_vector(conn)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT dimensions FROM index_versions WHERE id = %s",
            (index_version_id,),
        )
        idx_row = cur.fetchone()
        if idx_row is None:
            conn.rollback()
            raise ValueError(f"Index version {index_version_id} not found")
        expected_dim = int(idx_row[0])

        for chunk in chunks:
            emb = chunk["embedding"]
            if len(emb) != expected_dim:
                conn.rollback()
                raise ValueError(
                    f"Embedding dimension mismatch: got {len(emb)}, expected {expected_dim}"
                )

        cur.execute(
            """
            SELECT course_id, active_version_id, status, deleted_at
            FROM documents
            WHERE id = %s
            FOR UPDATE
            """,
            (document_id,),
        )
        doc_row = cur.fetchone()
        if doc_row is None:
            conn.rollback()
            return False

        course_id, old_active_id, doc_status, deleted_at = doc_row
        if doc_status == "deleted" or deleted_at is not None:
            cur.execute(
                "UPDATE document_versions SET status = 'deleted' WHERE id = %s",
                (version_id,),
            )
            conn.commit()
            return False

        cur.execute(
            """
            DELETE FROM document_chunks
            WHERE document_version_id = %s AND index_version_id = %s
            """,
            (version_id, index_version_id),
        )
        for chunk in chunks:
            vec = np.asarray(chunk["embedding"], dtype=np.float32)
            cur.execute(
                """
                INSERT INTO document_chunks (
                    document_id,
                    course_id,
                    document_version_id,
                    index_version_id,
                    page_number,
                    chunk_index,
                    content,
                    content_sha256,
                    embedding
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    document_id,
                    course_id,
                    version_id,
                    index_version_id,
                    chunk["page_number"],
                    chunk["chunk_index"],
                    chunk["content"],
                    compute_chunk_sha256(chunk["content"]),
                    vec,
                ),
            )

        if old_active_id is not None and str(old_active_id) != version_id:
            cur.execute(
                "UPDATE document_versions SET status = 'superseded' WHERE id = %s",
                (old_active_id,),
            )
        cur.execute(
            """
            UPDATE document_versions
            SET status = 'ready', page_count = %s, published_at = now()
            WHERE id = %s
            """,
            (page_count, version_id),
        )
        cur.execute(
            """
            UPDATE documents
            SET active_version_id = %s, page_count = %s, status = 'ready'
            WHERE id = %s
            """,
            (version_id, page_count, document_id),
        )
    conn.commit()
    return True


def fail_staging_version(conn: psycopg.Connection, version_id: str) -> None:
    """Mark a staged version failed without disturbing the currently active version."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE document_versions
            SET status = 'failed'
            WHERE id = %s AND status = 'staging'
            """,
            (version_id,),
        )
    conn.commit()


def soft_delete_document(conn: psycopg.Connection, document_id: str) -> bool:
    """Tombstone document, purge chunks, mark versions deleted, and drop queued jobs."""
    with conn.cursor() as cur:
        cur.execute(
            """
            UPDATE documents
            SET status = 'deleted', deleted_at = now(), active_version_id = NULL
            WHERE id = %s AND deleted_at IS NULL
            """,
            (document_id,),
        )
        if cur.rowcount == 0:
            conn.commit()
            return False

        cur.execute(
            "UPDATE document_versions SET status = 'deleted' WHERE document_id = %s",
            (document_id,),
        )
        cur.execute(
            "DELETE FROM document_chunks WHERE document_id = %s",
            (document_id,),
        )
        cur.execute(
            """
            DELETE FROM ingestion_jobs
            WHERE document_id = %s AND status IN ('pending', 'running')
            """,
            (document_id,),
        )
    conn.commit()
    return True


def retrieve_visible_chunks(
    conn: psycopg.Connection,
    course_id: str,
    query_embedding: Sequence[float],
    index_version_id: str | None = None,
    limit: int = 5,
) -> list[dict]:
    """Retrieve only ready, non-deleted active-version chunks for a single index version."""
    register_vector(conn)
    if index_version_id is None:
        active = get_active_index_version(conn)
        if active is None:
            return []
        index_version_id = active["id"]
        expected_dim = active["dimensions"]
    else:
        with conn.cursor() as cur:
            cur.execute("SELECT dimensions FROM index_versions WHERE id = %s", (index_version_id,))
            row = cur.fetchone()
            if row is None:
                raise ValueError(f"Index version {index_version_id} not found")
            expected_dim = int(row[0])

    q_vec = np.asarray(query_embedding, dtype=np.float32)
    if len(q_vec) != expected_dim:
        raise ValueError(
            f"Query embedding dimension mismatch: got {len(q_vec)}, expected {expected_dim}"
        )

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT
                dc.id,
                dc.document_id,
                dc.document_version_id,
                dc.index_version_id,
                d.filename,
                dc.page_number,
                dc.chunk_index,
                dc.content,
                1 - (dc.embedding <=> %s) AS score
            FROM document_chunks dc
            JOIN documents d ON d.id = dc.document_id
            WHERE dc.course_id = %s
              AND d.deleted_at IS NULL
              AND d.status = 'ready'
              AND dc.document_version_id = d.active_version_id
              AND dc.index_version_id = %s
              AND dc.embedding IS NOT NULL
            ORDER BY dc.embedding <=> %s
            LIMIT %s
            """,
            (q_vec, course_id, index_version_id, q_vec, limit),
        )
        rows = cur.fetchall()
    return [
        {
            "chunk_id": str(r[0]),
            "document_id": str(r[1]),
            "document_version_id": str(r[2]),
            "index_version_id": str(r[3]),
            "filename": r[4],
            "page_number": r[5],
            "chunk_index": r[6],
            "content": r[7],
            "score": float(r[8]),
        }
        for r in rows
    ]


def run_resumable_backfill(
    conn: psycopg.Connection,
    source_index_id: str,
    target_index_id: str,
    embed_fn: Callable[[list[str]], list[np.ndarray]],
    batch_size: int = 2,
    max_batches: int | None = None,
) -> dict:
    """Resumably backfill active-version chunks from source to target index version."""
    register_vector(conn)
    with conn.cursor() as cur:
        cur.execute(
            "SELECT dimensions, backfill_cursor, backfilled_chunks FROM index_versions WHERE id = %s",
            (target_index_id,),
        )
        trow = cur.fetchone()
        if trow is None:
            raise ValueError(f"Target index version {target_index_id} not found")
        target_dim, cursor_id, backfilled_total = int(trow[0]), trow[1], int(trow[2])

    batches_run = 0
    newly_written = 0
    completed = False

    while True:
        if max_batches is not None and batches_run >= max_batches:
            break
        with conn.cursor() as cur:
            if cursor_id is None:
                cur.execute(
                    """
                    SELECT dc.id, dc.document_id, dc.course_id, dc.document_version_id,
                           dc.page_number, dc.chunk_index, dc.content, dc.content_sha256
                    FROM document_chunks dc
                    JOIN documents d ON d.id = dc.document_id
                    WHERE dc.index_version_id = %s
                      AND d.deleted_at IS NULL
                      AND d.status = 'ready'
                      AND dc.document_version_id = d.active_version_id
                    ORDER BY dc.id ASC
                    LIMIT %s
                    """,
                    (source_index_id, batch_size),
                )
            else:
                cur.execute(
                    """
                    SELECT dc.id, dc.document_id, dc.course_id, dc.document_version_id,
                           dc.page_number, dc.chunk_index, dc.content, dc.content_sha256
                    FROM document_chunks dc
                    JOIN documents d ON d.id = dc.document_id
                    WHERE dc.index_version_id = %s
                      AND d.deleted_at IS NULL
                      AND d.status = 'ready'
                      AND dc.document_version_id = d.active_version_id
                      AND dc.id > %s
                    ORDER BY dc.id ASC
                    LIMIT %s
                    """,
                    (source_index_id, cursor_id, batch_size),
                )
            rows = cur.fetchall()

        if not rows:
            with conn.cursor() as cur:
                cur.execute(
                    "UPDATE index_versions SET status = 'ready' WHERE id = %s AND status = 'building'",
                    (target_index_id,),
                )
            conn.commit()
            completed = True
            break

        embeddings = embed_fn([r[6] for r in rows])
        if len(embeddings) != len(rows):
            raise ValueError("embed_fn returned unexpected number of embeddings")
        for emb in embeddings:
            if len(emb) != target_dim:
                raise ValueError(f"Backfill dimension mismatch: got {len(emb)}, expected {target_dim}")

        batch_inserted = 0
        with conn.cursor() as cur:
            for r, emb in zip(rows, embeddings):
                vec = np.asarray(emb, dtype=np.float32)
                cur.execute(
                    """
                    INSERT INTO document_chunks (
                        document_id, course_id, document_version_id, index_version_id,
                        page_number, chunk_index, content, content_sha256, embedding
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (document_version_id, index_version_id, page_number, chunk_index)
                    WHERE document_version_id IS NOT NULL AND index_version_id IS NOT NULL
                    DO NOTHING
                    """,
                    (r[1], r[2], r[3], target_index_id, r[4], r[5], r[6], r[7], vec),
                )
                batch_inserted += cur.rowcount

            cursor_id = rows[-1][0]
            backfilled_total += batch_inserted
            cur.execute(
                """
                UPDATE index_versions
                SET backfill_cursor = %s, backfilled_chunks = %s
                WHERE id = %s
                """,
                (cursor_id, backfilled_total, target_index_id),
            )
        conn.commit()
        batches_run += 1
        newly_written += batch_inserted

    return {
        "batches_run": batches_run,
        "newly_written": newly_written,
        "total_backfilled": backfilled_total,
        "completed": completed,
        "cursor": str(cursor_id) if cursor_id else None,
    }


def switch_active_index_version(conn: psycopg.Connection, target_index_id: str) -> dict:
    """Atomically activate a ready index version after verifying full active-doc coverage."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, status FROM index_versions WHERE id = %s FOR UPDATE",
            (target_index_id,),
        )
        trow = cur.fetchone()
        if trow is None:
            conn.rollback()
            raise ValueError(f"Index version {target_index_id} not found")
        if trow[1] not in ("ready", "retired", "active"):
            conn.rollback()
            raise RuntimeError(f"Cannot activate index version in status '{trow[1]}'")

        # Ensure zero active documents are missing target index chunks.
        cur.execute(
            """
            SELECT count(*)
            FROM documents d
            WHERE d.deleted_at IS NULL
              AND d.status = 'ready'
              AND d.active_version_id IS NOT NULL
              AND NOT EXISTS (
                  SELECT 1 FROM document_chunks dc
                  WHERE dc.document_version_id = d.active_version_id
                    AND dc.index_version_id = %s
              )
            """,
            (target_index_id,),
        )
        missing_docs = int(cur.fetchone()[0])
        if missing_docs > 0:
            conn.rollback()
            raise RuntimeError(
                f"Cannot switch index version: {missing_docs} active document(s) missing embeddings"
            )

        cur.execute("SELECT id FROM index_versions WHERE is_active = true FOR UPDATE")
        prev_row = cur.fetchone()
        prev_id = str(prev_row[0]) if prev_row else None

        if prev_id and prev_id != target_index_id:
            cur.execute(
                "UPDATE index_versions SET is_active = false, status = 'retired' WHERE id = %s",
                (prev_id,),
            )
        cur.execute(
            "UPDATE index_versions SET is_active = true, status = 'active', activated_at = now() WHERE id = %s",
            (target_index_id,),
        )
    conn.commit()
    return {"previous_index_id": prev_id, "active_index_id": target_index_id}


def rollback_active_index_version(conn: psycopg.Connection, previous_index_id: str) -> dict:
    """Atomically roll back active retrieval to a previously retired ready index version."""
    return switch_active_index_version(conn, previous_index_id)
