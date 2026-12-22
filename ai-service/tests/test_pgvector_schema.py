import os
from pathlib import Path

import psycopg
import pytest


TEST_DB_URL = os.environ.get("CAMPUSAI_LOCAL_TEST_DB_URL")
SCHEMA_SQL = Path(__file__).resolve().parents[1] / "sql" / "001_ai_schema.sql"


@pytest.mark.skipif(not TEST_DB_URL, reason="CAMPUSAI_LOCAL_TEST_DB_URL not set")
def test_ai_schema_sql_applies_and_has_pgvector():
    with psycopg.connect(TEST_DB_URL, autocommit=True) as conn:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL.read_text(encoding="utf-8"))
            cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            row = cur.fetchone()
            assert row is not None
            cur.execute(
                """
                SELECT table_name FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_name IN ('courses', 'documents', 'document_chunks')
                """
            )
            tables = {r[0] for r in cur.fetchall()}
            assert tables == {"courses", "documents", "document_chunks"}
