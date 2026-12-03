"""Owner-scoped dashboard/workspace queries on disposable PostgreSQL, no live data."""
import os
from evaluation.phase3.run import DSN

def main():
    os.environ.update(DATABASE_URL=DSN,SUPABASE_URL="https://example.invalid",
                      SUPABASE_ANON_KEY="benchmark-only",DB_POOL_ENABLED="true",DB_POOL_MAX_SIZE="1")
    from app.db.database import get_connection,close_pool
    from app.db.course_repository import course_overview,course_workspace
    try:
        with get_connection() as conn:
            assert conn.execute("SELECT current_database(),current_user").fetchone()==("campusai_eval","campusai_eval")
            conn.execute("CREATE TEMP TABLE courses(id text PRIMARY KEY,user_id text,name text,code text,created_at timestamptz)")
            conn.execute("CREATE TEMP TABLE documents(id text PRIMARY KEY,course_id text,filename text,page_count int,status text,created_at timestamptz)")
            conn.execute("CREATE TEMP TABLE concept_mastery(course_id text,attempts int,correct int)")
            conn.execute("INSERT INTO courses VALUES ('a','owner','A','A1',now()),('b','owner','B',NULL,now()),('private','other','Private',NULL,now())")
            conn.execute("INSERT INTO documents VALUES ('d1','a','lecture.pdf',1,'ready',now()),('d2','a','pending.pdf',0,'processing',now()),('d3','private','private.pdf',1,'ready',now())")
            conn.execute("INSERT INTO concept_mastery VALUES ('a',2,1),('a',8,7),('private',500,500)")
        result=course_overview("owner")
        assert {c["id"] for c in result["courses"]}=={"a","b"}
        assert result["metrics"]=={"a":{"documents":2,"attempts":10,"accuracy":80},"b":{"documents":0,"attempts":0,"accuracy":None}}
        assert course_overview("unknown")=={"courses":[],"metrics":{}}
        assert course_workspace("private","owner") is None
        assert course_workspace("a","other") is None
        assert course_workspace("b","owner")["documents"]==[]
        workspace=course_workspace("a","owner")
        assert workspace["course"]["user_id"]=="owner"
        assert {d["id"] for d in workspace["documents"]}=={"d1","d2"}
        print("Batched course overview/workspace SQL, weighted accuracy, empty courses and owner isolation passed.")
    finally:
        close_pool()

if __name__=="__main__":
    main()
