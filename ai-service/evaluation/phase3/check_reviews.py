"""Exercise exact additive DDL and review transaction logic on disposable PostgreSQL."""
import os
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from evaluation.phase3.run import DSN

def main():
    os.environ.update(DATABASE_URL=DSN,SUPABASE_URL="https://example.invalid",
                      SUPABASE_ANON_KEY="benchmark-only",DB_POOL_ENABLED="true",DB_POOL_MAX_SIZE="4")
    import psycopg
    from app.db.database import get_connection,close_pool
    from app.db.review_repository import due_cards,record_review,ReviewConflict,review_available
    course,other,owner,stranger,card,private=[str(uuid4()) for _ in range(6)]
    with psycopg.connect(DSN) as conn:
        assert conn.execute("SELECT current_database(),current_user").fetchone()==("campusai_eval","campusai_eval")
        conn.execute("CREATE ROLE anon NOLOGIN")
        conn.execute("CREATE ROLE authenticated NOLOGIN")
        conn.execute("CREATE TABLE public.courses (id uuid PRIMARY KEY,user_id uuid NOT NULL)")
        conn.execute("""CREATE TABLE public.flashcards (id uuid PRIMARY KEY,course_id uuid REFERENCES public.courses(id),
            front text,back text,topic text,source_page int,created_at timestamptz DEFAULT now())""")
        ddl=Path("sql/flashcard_review_state.sql").read_text()
        conn.execute(ddl)
        conn.execute(ddl)
        assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE oid='public.flashcard_review_state'::regclass").fetchone()==(True,)
        assert conn.execute("SELECT has_table_privilege('anon','public.flashcard_review_state','SELECT'), has_table_privilege('authenticated','public.flashcard_review_state','INSERT')").fetchone()==(False,False)
        conn.execute("INSERT INTO public.courses VALUES (%s,%s),(%s,%s)",(course,owner,other,stranger))
        conn.execute("INSERT INTO public.flashcards(id,course_id,front,back,topic,source_page) VALUES (%s,%s,'Q','A','TCP',1),(%s,%s,'private','A','DNS',1)",(card,course,private,other))
    try:
        assert review_available()
        assert due_cards(course,owner)["due_count"]==1
        assert due_cards(course,stranger)["due_count"]==0
        assert record_review(course,owner,private,"good",0,str(uuid4())) is None
        request=str(uuid4())
        state=record_review(course,owner,card,"good",0,request)
        assert state["version"]==1 and state["interval_minutes"]==1440
        assert record_review(course,owner,card,"good",0,request)==state
        assert due_cards(course,owner)["due_count"]==0
        with get_connection() as conn:
            conn.execute("UPDATE public.flashcard_review_state SET due_at=now()-interval '1 minute' WHERE flashcard_id=%s",(card,))
        def compete(_):
            try:
                return record_review(course,owner,card,"again",1,str(uuid4()))["version"]
            except ReviewConflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(compete,range(2)))
        assert set(results)=={2,"conflict"}
        with get_connection() as conn:
            conn.execute("DELETE FROM public.flashcards WHERE id=%s",(card,))
            assert conn.execute("SELECT count(*) FROM public.flashcard_review_state WHERE flashcard_id=%s",(card,)).fetchone()==(0,)
        print("Review migration, RLS/grants, due queue, course isolation, retries, concurrent updates and cascade passed.")
    finally:
        close_pool()
        with psycopg.connect(DSN) as conn:
            conn.execute("DROP TABLE public.flashcard_review_state, public.flashcards, public.courses")
            conn.execute("DROP ROLE anon, authenticated")

if __name__=="__main__":
    main()
