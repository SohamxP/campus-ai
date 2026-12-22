from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import uuid

import numpy as np
import psycopg
import pytest

from app.db.lifecycle import (
    create_staging_version,
    fail_staging_version,
    get_active_index_version,
    publish_version_chunks,
    register_index_version,
    retrieve_visible_chunks,
    rollback_active_index_version,
    run_resumable_backfill,
    soft_delete_document,
    switch_active_index_version,
)
from app.worker.queue import enqueue_job


TEST_DB_URL = os.environ.get("CAMPUSAI_LOCAL_TEST_DB_URL")
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _unit_vec(index: int, dim: int = 384) -> np.ndarray:
    v = np.zeros(dim, dtype=np.float32)
    v[index] = 1.0
    return v


@pytest.fixture
def pg_conn():
    if not TEST_DB_URL:
        pytest.skip("CAMPUSAI_LOCAL_TEST_DB_URL not set")
    with psycopg.connect(TEST_DB_URL) as conn:
        with conn.cursor() as cur:
            for fname in ("001_ai_schema.sql", "002_ingestion_queue.sql", "003_document_lifecycle.sql"):
                cur.execute((SQL_DIR / fname).read_text(encoding="utf-8"))
            cur.execute(
                "TRUNCATE ingestion_jobs, document_chunks, document_versions, documents, courses, index_versions CASCADE"
            )
        conn.commit()
        yield conn


def _seed_doc(conn: psycopg.Connection, course_id: str | None = None, filename: str = "notes.pdf") -> tuple[str, str]:
    with conn.cursor() as cur:
        if course_id is None:
            cur.execute("INSERT INTO courses (user_id, name) VALUES (%s, 'CS') RETURNING id", (str(uuid.uuid4()),))
            course_id = str(cur.fetchone()[0])
        cur.execute(
            "INSERT INTO documents (course_id, filename, status) VALUES (%s, %s, 'processing') RETURNING id",
            (course_id, filename),
        )
        doc_id = str(cur.fetchone()[0])
    conn.commit()
    return course_id, doc_id


def test_failed_replacement_keeps_previous_version_visible(pg_conn):
    idx = register_index_version(pg_conn, "minilm-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)
    cid, did = _seed_doc(pg_conn)

    v1 = create_staging_version(pg_conn, did, "sha-v1")
    assert v1["version_number"] == 1
    assert publish_version_chunks(
        pg_conn, did, v1["id"], idx["id"],
        [{"page_number": 1, "chunk_index": 0, "content": "version one content", "embedding": _unit_vec(0)}],
        page_count=1,
    ) is True

    # v2 stages and fails — v1 must remain the only visible version.
    v2 = create_staging_version(pg_conn, did, "sha-v2")
    assert v2["version_number"] == 2
    fail_staging_version(pg_conn, v2["id"])
    vis = retrieve_visible_chunks(pg_conn, cid, _unit_vec(0))
    assert [r["content"] for r in vis] == ["version one content"]

    # v3 succeeds — atomic switch hides v1 immediately.
    v3 = create_staging_version(pg_conn, did, "sha-v3")
    assert v3["version_number"] == 3
    assert publish_version_chunks(
        pg_conn, did, v3["id"], idx["id"],
        [{"page_number": 1, "chunk_index": 0, "content": "version three content", "embedding": _unit_vec(0)}],
        page_count=2,
    ) is True
    vis = retrieve_visible_chunks(pg_conn, cid, _unit_vec(0))
    assert [r["content"] for r in vis] == ["version three content"]


def test_delete_during_ingestion_blocks_late_publish(pg_conn):
    idx = register_index_version(pg_conn, "minilm-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)
    cid, did = _seed_doc(pg_conn)
    v1 = create_staging_version(pg_conn, did, "sha-1")
    enqueue_job(pg_conn, did, cid, payload_bytes=b"inflight", filename="notes.pdf")

    assert soft_delete_document(pg_conn, did) is True
    published = publish_version_chunks(
        pg_conn, did, v1["id"], idx["id"],
        [{"page_number": 1, "chunk_index": 0, "content": "should not appear", "embedding": _unit_vec(0)}],
        page_count=1,
    )
    assert published is False
    assert retrieve_visible_chunks(pg_conn, cid, _unit_vec(0)) == []

    with pg_conn.cursor() as cur:
        cur.execute("SELECT status FROM document_versions WHERE id = %s", (v1["id"],))
        assert cur.fetchone()[0] == "deleted"
        cur.execute("SELECT count(*) FROM ingestion_jobs WHERE document_id = %s", (did,))
        assert cur.fetchone()[0] == 0


def test_concurrent_version_updates_stay_consistent(pg_conn):
    idx = register_index_version(pg_conn, "minilm-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)
    cid, did = _seed_doc(pg_conn)

    def update_doc(label: str) -> int:
        with psycopg.connect(TEST_DB_URL) as wconn:
            ver = create_staging_version(wconn, did, f"sha-{label}")
            ok = publish_version_chunks(
                wconn, did, ver["id"], idx["id"],
                [{"page_number": 1, "chunk_index": 0, "content": label, "embedding": _unit_vec(0)}],
                page_count=1,
            )
            assert ok is True
            return ver["version_number"]

    with ThreadPoolExecutor(max_workers=3) as pool:
        ver_nums = list(pool.map(update_doc, ["update-a", "update-b", "update-c"]))

    assert sorted(ver_nums) == [1, 2, 3]
    vis = retrieve_visible_chunks(pg_conn, cid, _unit_vec(0))
    assert len(vis) == 1
    assert vis[0]["content"] in {"update-a", "update-b", "update-c"}


def test_dimension_mismatch_rejected(pg_conn):
    idx = register_index_version(pg_conn, "minilm-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)
    cid, did = _seed_doc(pg_conn)
    v1 = create_staging_version(pg_conn, did, "sha-bad")

    with pytest.raises(ValueError, match="dimension mismatch"):
        publish_version_chunks(
            pg_conn, did, v1["id"], idx["id"],
            [{"page_number": 1, "chunk_index": 0, "content": "wrong dim", "embedding": _unit_vec(0, dim=128)}],
            page_count=1,
        )
    with pytest.raises(ValueError, match="dimension mismatch"):
        retrieve_visible_chunks(pg_conn, cid, _unit_vec(0, dim=128))


def test_interrupted_resumable_backfill_atomic_switch_and_rollback(pg_conn):
    idx_v1 = register_index_version(pg_conn, "minilm-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)
    idx_v2 = register_index_version(pg_conn, "minilm-v2", "all-MiniLM-L6-v2", "rev2", 384, activate=False)
    cid, _ = _seed_doc(pg_conn, filename="seed.pdf")

    for i in range(4):
        _, did = _seed_doc(pg_conn, course_id=cid, filename=f"doc{i}.pdf")
        v = create_staging_version(pg_conn, did, f"sha-{i}")
        publish_version_chunks(
            pg_conn, did, v["id"], idx_v1["id"],
            [{"page_number": 1, "chunk_index": 0, "content": f"doc {i}", "embedding": _unit_vec(0)}],
            page_count=1,
        )

    # Cannot switch while building
    with pytest.raises(RuntimeError, match="building"):
        switch_active_index_version(pg_conn, idx_v2["id"])

    # First pass stops after 1 batch of 2 (simulating interruption)
    p1 = run_resumable_backfill(
        pg_conn, idx_v1["id"], idx_v2["id"],
        embed_fn=lambda texts: [_unit_vec(1) for _ in texts],
        batch_size=2,
        max_batches=1,
    )
    assert p1["completed"] is False
    assert p1["total_backfilled"] == 2

    # Resume from saved cursor completes remaining 2 chunks without duplicates
    p2 = run_resumable_backfill(
        pg_conn, idx_v1["id"], idx_v2["id"],
        embed_fn=lambda texts: [_unit_vec(1) for _ in texts],
        batch_size=2,
    )
    assert p2["completed"] is True
    assert p2["total_backfilled"] == 4

    # Active index is still v1 until atomic switch
    vis_v1 = retrieve_visible_chunks(pg_conn, cid, _unit_vec(1), limit=10)
    assert len(vis_v1) == 4
    assert all(r["index_version_id"] == idx_v1["id"] for r in vis_v1)

    sw = switch_active_index_version(pg_conn, idx_v2["id"])
    assert sw == {"previous_index_id": idx_v1["id"], "active_index_id": idx_v2["id"]}
    assert get_active_index_version(pg_conn)["id"] == idx_v2["id"]
    vis_v2 = retrieve_visible_chunks(pg_conn, cid, _unit_vec(1), limit=10)
    assert all(r["index_version_id"] == idx_v2["id"] for r in vis_v2)

    rb = rollback_active_index_version(pg_conn, idx_v1["id"])
    assert rb == {"previous_index_id": idx_v2["id"], "active_index_id": idx_v1["id"]}
    assert get_active_index_version(pg_conn)["id"] == idx_v1["id"]
