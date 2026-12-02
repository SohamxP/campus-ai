"""Real PostgreSQL integration check on the isolated benchmark DB only."""
import os
from time import perf_counter
from statistics import median

from evaluation.phase3.run import DSN


def main():
    os.environ.update(DATABASE_URL=DSN, SUPABASE_URL="https://example.invalid",
                      SUPABASE_ANON_KEY="benchmark-only", DB_POOL_ENABLED="true",
                      DB_POOL_MAX_SIZE="1", OPENAI_API_KEY="", GEMINI_API_KEY="")
    from app.core_config import settings
    from app.db.database import get_connection, close_pool
    from app.db.study_repository import get_course_topics
    import psycopg
    assert settings.database_url == DSN and settings.db_pool_max_size == 1

    try:
        with get_connection() as conn:
            assert conn.execute("SELECT current_database(), current_user").fetchone() == ("campusai_eval", "campusai_eval")
            pid = conn.execute("SELECT pg_backend_pid()").fetchone()[0]
            conn.execute("CREATE TEMP TABLE pool_probe (n integer)")
            conn.execute("INSERT INTO pool_probe VALUES (1)")
            conn.execute("CREATE TEMP TABLE course_topics (course_id text, name text)")
            conn.execute("CREATE TEMP TABLE quiz_questions (course_id text, topic text)")
            conn.execute("CREATE TEMP TABLE flashcards (course_id text, topic text)")
            conn.execute("INSERT INTO quiz_questions VALUES ('a','TCP'),('b','Private')")
            conn.execute("INSERT INTO flashcards VALUES ('a','TCP'),('a','Routing')")
        try:
            with get_connection() as conn:
                conn.execute("INSERT INTO pool_probe VALUES (2)")
                raise ValueError("force rollback")
        except ValueError:
            pass
        with get_connection() as conn:
            assert conn.execute("SELECT pg_backend_pid()").fetchone()[0] == pid
            assert conn.execute("SELECT n FROM pool_probe ORDER BY n").fetchall() == [(1,)]
        assert get_course_topics("a") == ["TCP", "Routing"]
        assert get_course_topics("b") == ["Private"]
        assert get_course_topics("empty") == []
        with get_connection() as conn:
            conn.execute("INSERT INTO course_topics VALUES ('a','Curated')")
        assert get_course_topics("a") == ["Curated"]

        pooled, direct = [], []
        for _ in range(15):
            start = perf_counter()
            with get_connection() as conn:
                conn.execute("SELECT 1").fetchone()
            pooled.append((perf_counter()-start)*1000)
            start = perf_counter()
            with psycopg.connect(DSN, prepare_threshold=None, connect_timeout=5) as conn:
                conn.execute("SELECT 1").fetchone()
            direct.append((perf_counter()-start)*1000)
        print(f"Connection probe: pooled p50={median(pooled):.3f} ms; direct p50={median(direct):.3f} ms (local SELECT 1)")
        print("Pool reuse, commit/rollback, topic discovery and course isolation passed.")
    finally:
        close_pool()


if __name__ == "__main__":
    main()
