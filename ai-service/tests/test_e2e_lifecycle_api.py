"""Task 6b: End-to-end API, durable queue, lifecycle, crash recovery & rollback tests."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import subprocess
import sys
import time
import uuid

from fastapi.testclient import TestClient
import numpy as np
import psycopg
import pytest

from app.api import documents as documents_api
from app.api import query as query_api
from app.auth.dependencies import get_current_user_id
from app.core_config import settings
from app.db import retrieval_repository
from app.db.lifecycle import (
    register_index_version,
    rollback_active_index_version,
    run_resumable_backfill,
    switch_active_index_version,
)
from app.main import app
from app.worker.runner import run_worker_loop


TEST_DB_URL = os.environ.get("CAMPUSAI_LOCAL_TEST_DB_URL")
SQL_DIR = Path(__file__).resolve().parents[1] / "sql"


def _unit_vec(idx: int = 0) -> list[float]:
    v = [0.0] * 384
    v[idx] = 1.0
    return v


def _make_worker_processor(tag_map: dict[bytes, tuple[str, int]]):
    def proc(job: dict, progress_cb):
        payload = job["payload_bytes"] or b""
        if payload.startswith(b"SLEEP:"):
            time.sleep(float(payload.decode().split(":", 1)[1]))
        text, dim_idx = tag_map.get(payload, (payload.decode("utf-8", errors="ignore"), 0))
        progress_cb("embedding", 60, 2)
        vec = np.asarray(_unit_vec(dim_idx), dtype=np.float32)
        return (
            [
                {"page_number": 1, "chunk_index": 0, "content": f"{text} alpha", "embedding": vec},
                {"page_number": 1, "chunk_index": 1, "content": f"{text} beta", "embedding": vec},
            ],
            1,
        )

    return proc


@pytest.fixture
def e2e_env(monkeypatch):
    if not TEST_DB_URL:
        pytest.skip("CAMPUSAI_LOCAL_TEST_DB_URL not set")

    user_id = str(uuid.uuid4())
    with psycopg.connect(TEST_DB_URL) as conn:
        with conn.cursor() as cur:
            for fname in (
                "001_ai_schema.sql",
                "002_ingestion_queue.sql",
                "003_document_lifecycle.sql",
                "004_queue_lifecycle_link.sql",
            ):
                cur.execute((SQL_DIR / fname).read_text(encoding="utf-8"))
            cur.execute(
                "TRUNCATE ingestion_jobs, document_chunks, document_versions, documents, courses, index_versions CASCADE"
            )
            cur.execute(
                "INSERT INTO courses (user_id, name) VALUES (%s, 'E2E Course') RETURNING id",
                (user_id,),
            )
            course_id = str(cur.fetchone()[0])
        conn.commit()
        idx_v1 = register_index_version(conn, "minilm-v1", "all-MiniLM-L6-v2", "rev1", 384, activate=True)

    monkeypatch.setattr(settings, "database_url", TEST_DB_URL)
    monkeypatch.setattr(settings, "ingestion_mode", "queue")
    monkeypatch.setattr(settings, "lifecycle_enabled", True)
    monkeypatch.setattr(documents_api, "require_course_owner", lambda cid, uid: {"id": cid, "user_id": uid})
    monkeypatch.setattr(query_api, "require_course_owner", lambda cid, uid: {"id": cid, "user_id": uid})
    monkeypatch.setattr(query_api, "create_embedding", lambda _q: _unit_vec(0))
    app.dependency_overrides[get_current_user_id] = lambda: user_id

    try:
        yield {
            "client": TestClient(app),
            "course_id": course_id,
            "user_id": user_id,
            "idx_v1": idx_v1,
        }
    finally:
        app.dependency_overrides.clear()


def test_e2e_upload_replace_retrieve_crash_delete_and_rollback(e2e_env):
    client = e2e_env["client"]
    cid = e2e_env["course_id"]
    idx_v1 = e2e_env["idx_v1"]

    # 1. Upload v1 via real FastAPI route -> durable queue
    r_up = client.post(
        f"/courses/{cid}/documents",
        files={"file": ("lec1.pdf", b"V1_BODY", "application/pdf")},
    )
    assert r_up.status_code == 200, r_up.text
    up_data = r_up.json()
    doc_id = up_data["document_id"]
    assert up_data["status"] == "queued"
    assert up_data["version_number"] == 1

    # Before worker completes, retrieval sees 0 chunks (no partial visibility).
    r_q0 = client.post("/query/retrieve", json={"course_id": cid, "question": "alpha", "limit": 5})
    assert r_q0.status_code == 200
    assert r_q0.json()["results"] == []

    # Process v1
    run_worker_loop(
        dsn=TEST_DB_URL,
        worker_id="w-v1",
        concurrency=1,
        max_jobs=1,
        exit_when_idle_s=0.2,
        processor=_make_worker_processor({b"V1_BODY": ("version-one", 0)}),
    )

    r_q1 = client.post("/query/retrieve", json={"course_id": cid, "question": "version-one", "limit": 5})
    assert r_q1.status_code == 200
    assert {c["content"] for c in r_q1.json()["results"]} == {"version-one alpha", "version-one beta"}

    r_qh1 = client.post("/query/retrieve-hybrid", json={"course_id": cid, "question": "version-one", "limit": 5})
    assert r_qh1.status_code == 200
    assert {c["content"] for c in r_qh1.json()["results"]} == {"version-one alpha", "version-one beta"}

    # 2. Replace with v2 — while v2 is queued, retrieval MUST keep serving ONLY v1.
    r_rep = client.post(
        f"/documents/{doc_id}/replace",
        files={"file": ("lec1.pdf", b"V2_BODY", "application/pdf")},
    )
    assert r_rep.status_code == 200, r_rep.text
    assert r_rep.json()["version_number"] == 2

    r_q_during = client.post("/query/retrieve", json={"course_id": cid, "question": "alpha", "limit": 5})
    assert {c["content"] for c in r_q_during.json()["results"]} == {"version-one alpha", "version-one beta"}

    run_worker_loop(
        dsn=TEST_DB_URL,
        worker_id="w-v2",
        concurrency=1,
        max_jobs=1,
        exit_when_idle_s=0.2,
        processor=_make_worker_processor({b"V2_BODY": ("version-two", 0)}),
    )

    r_q2 = client.post("/query/retrieve", json={"course_id": cid, "question": "version-two", "limit": 5})
    assert {c["content"] for c in r_q2.json()["results"]} == {"version-two alpha", "version-two beta"}

    # 3. Replace with v3, kill real OS worker subprocess with SIGKILL mid-job, recover via lease expiry.
    r_rep3 = client.post(
        f"/documents/{doc_id}/replace",
        files={"file": ("lec1.pdf", b"SLEEP:5.0", "application/pdf")},
    )
    assert r_rep3.status_code == 200
    assert r_rep3.json()["version_number"] == 3

    ai_root = str(Path(__file__).resolve().parents[1])
    victim = subprocess.Popen(
        [
            sys.executable, "-m", "app.worker.runner",
            "--dsn", TEST_DB_URL, "--worker-id", "victim-6b",
            "--concurrency", "1", "--lease-seconds", "0.4", "--mode", "synthetic",
        ],
        cwd=ai_root,
    )
    deadline = time.time() + 5.0
    while time.time() < deadline:
        with psycopg.connect(TEST_DB_URL) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT status, lease_owner FROM ingestion_jobs WHERE id = %s",
                    (r_rep3.json()["job_id"],),
                )
                row = cur.fetchone()
        if row and row[0] == "running" and row[1] == "victim-6b":
            break
        time.sleep(0.05)
    os.kill(victim.pid, signal.SIGKILL)
    victim.wait(timeout=5)
    time.sleep(0.55)

    # Flip payload so rescuer publishes v3 cleanly with version_id preserved.
    with psycopg.connect(TEST_DB_URL) as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE ingestion_jobs SET payload_bytes = %s WHERE id = %s",
                (b"V3_RECOVERED", r_rep3.json()["job_id"]),
            )
        conn.commit()

    rescuer = subprocess.run(
        [
            sys.executable, "-m", "app.worker.runner",
            "--dsn", TEST_DB_URL, "--worker-id", "rescuer-6b",
            "--concurrency", "1", "--lease-seconds", "10",
            "--exit-when-idle-s", "0.3", "--mode", "synthetic",
        ],
        cwd=ai_root,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert rescuer.returncode == 0, rescuer.stderr

    r_q3 = client.post("/query/retrieve", json={"course_id": cid, "question": "V3_RECOVERED", "limit": 5})
    assert {c["content"] for c in r_q3.json()["results"]} == {"V3_RECOVERED chunk 0", "V3_RECOVERED chunk 1"}

    # 4. Backfill idx_v2, atomic switch -> retrieval sees idx_v2, rollback -> sees idx_v1.
    with psycopg.connect(TEST_DB_URL) as conn:
        idx_v2 = register_index_version(conn, "minilm-v2", "all-MiniLM-L6-v2", "rev2", 384, activate=False)
        bf = run_resumable_backfill(
            conn, idx_v1["id"], idx_v2["id"],
            embed_fn=lambda texts: [np.asarray(_unit_vec(1), dtype=np.float32) for _ in texts],
            batch_size=1,
        )
        assert bf["completed"] is True and bf["total_backfilled"] == 2
        switch_active_index_version(conn, idx_v2["id"])

    # Score against _unit_vec(0) is 0.0 on idx_v2 (vectors sit at axis 1) vs 1.0 on idx_v1.
    v2_scores = retrieval_repository.retrieve_vector_chunks(cid, _unit_vec(0), limit=5)
    assert len(v2_scores) == 2 and all(abs(c["score"]) < 1e-5 for c in v2_scores)

    with psycopg.connect(TEST_DB_URL) as conn:
        rollback_active_index_version(conn, idx_v1["id"])
    v1_scores = retrieval_repository.retrieve_vector_chunks(cid, _unit_vec(0), limit=5)
    assert len(v1_scores) == 2 and all(abs(c["score"] - 1.0) < 1e-5 for c in v1_scores)

    # 5. Delete document via API -> retrieval immediately returns 0 chunks; 2nd delete -> 404.
    r_del = client.delete(f"/documents/{doc_id}")
    assert r_del.status_code == 200 and r_del.json()["deleted"] is True
    assert client.delete(f"/documents/{doc_id}").status_code == 404
    assert client.post("/query/retrieve", json={"course_id": cid, "question": "V3_RECOVERED", "limit": 5}).json()["results"] == []
    assert client.post("/query/retrieve-hybrid", json={"course_id": cid, "question": "V3_RECOVERED", "limit": 5}).json()["results"] == []
