"""Exercise real adaptive-history and focused retrieval SQL on isolated PostgreSQL."""
import os
from evaluation.phase3.run import DSN

def main():
    os.environ.update(DATABASE_URL=DSN,SUPABASE_URL="https://example.invalid",
        SUPABASE_ANON_KEY="benchmark-only",DB_POOL_ENABLED="true",DB_POOL_MAX_SIZE="1")
    from app.db.database import get_connection, close_pool
    from app.db.study_repository import get_adaptive_history, get_topic_chunks
    from app.services.adaptive_learning import profile_topics, allocate_questions
    try:
        with get_connection() as conn:
            assert conn.execute("SELECT current_database(),current_user").fetchone() == ("campusai_eval","campusai_eval")
            conn.execute("CREATE TEMP TABLE quiz_questions (id int, course_id text, topic text)")
            conn.execute("CREATE TEMP TABLE quiz_attempts (id int, question_id int, is_correct boolean, created_at timestamptz)")
            conn.execute("CREATE TEMP TABLE documents (id int, course_id text, status text)")
            conn.execute("CREATE TEMP TABLE document_chunks (id int, document_id int, course_id text, page_number int, content text)")
            conn.execute("INSERT INTO quiz_questions VALUES (1,'a','TCP'),(2,'a','TCP'),(3,'a','TCP'),(4,'b','TCP')")
            conn.execute("INSERT INTO quiz_attempts VALUES (1,1,false,now()-interval '3 days'),(2,1,true,now()),(3,2,false,now()-interval '2 days'),(4,3,false,now()-interval '1 day'),(5,4,true,now())")
            conn.execute("INSERT INTO documents VALUES (1,'a','ready'),(2,'a','processing'),(3,'b','ready')")
            conn.execute("INSERT INTO document_chunks VALUES (1,1,'a',1,repeat('TCP reliable transport. ',8)),(2,2,'a',1,repeat('TCP unfinished. ',8)),(3,3,'b',1,repeat('TCP private. ',8))")
        history = get_adaptive_history("a")
        assert len(history) == 1 and len(history[0]["attempts"]) == 3
        assert all(not a["is_correct"] for a in history[0]["attempts"])
        assert get_adaptive_history("b")[0]["attempts"][0]["is_correct"]
        assert allocate_questions(profile_topics(history),5)["focus"][0]["topic"] == "TCP"
        assert [c["chunk_id"] for c in get_topic_chunks("a",["TCP","DNS"])["TCP"]] == ["1"]
        assert "DNS" not in get_topic_chunks("a",["DNS"])
        print("Adaptive first-attempt deduplication, course isolation and ready-source retrieval passed.")
    finally:
        close_pool()

if __name__ == "__main__":
    main()
