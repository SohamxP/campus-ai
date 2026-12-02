"""Exact saved-chat DDL and repository checks against disposable PostgreSQL."""
import os
from pathlib import Path
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
from evaluation.phase3.run import DSN

def main():
    os.environ.update(DATABASE_URL=DSN,SUPABASE_URL="https://example.invalid",
        SUPABASE_ANON_KEY="benchmark-only",DB_POOL_ENABLED="true",DB_POOL_MAX_SIZE="4")
    import psycopg
    from app.db import conversation_repository as repo
    from app.db.database import close_pool
    course,other,owner,stranger=map(str,[uuid4(),uuid4(),uuid4(),uuid4()])
    with psycopg.connect(DSN) as conn:
        assert conn.execute("SELECT current_database(),current_user").fetchone()==("campusai_eval","campusai_eval")
        conn.execute("CREATE ROLE anon NOLOGIN")
        conn.execute("CREATE ROLE authenticated NOLOGIN")
        conn.execute("CREATE TABLE public.courses(id uuid PRIMARY KEY,user_id uuid NOT NULL)")
        ddl=Path("sql/saved_conversations.sql").read_text()
        conn.execute(ddl);conn.execute(ddl)
        assert conn.execute("SELECT relrowsecurity FROM pg_class WHERE oid='public.saved_conversations'::regclass").fetchone()==(True,)
        assert conn.execute("SELECT has_table_privilege('anon','public.saved_conversations','SELECT'),has_table_privilege('authenticated','public.saved_conversations','UPDATE')").fetchone()==(False,False)
        conn.execute("INSERT INTO public.courses VALUES (%s,%s),(%s,%s)",(course,owner,other,stranger))
    try:
        assert repo.available()
        assert repo.create_chat(course,stranger) is None
        chat=repo.create_chat(course,owner)["id"]
        assert repo.load_chat(course,stranger,chat) is None
        assert repo.list_chats(other,stranger)==[]
        assert not repo.delete_chat(course,stranger,chat)
        reply={"question":"BFS","answer":"Queue","context_mode":"standalone","sources":[]}
        def compete(_):
            try:
                return repo.append_turn(course,owner,chat,0,reply)["revision"]
            except repo.ConversationConflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as executor:
            assert set(executor.map(compete,range(2)))=={1,"conflict"}
        assert repo.load_chat(course,owner,chat)["turns"]==[reply]
        assert repo.delete_chat(course,owner,chat)
        assert repo.load_chat(course,owner,chat) is None
        second=repo.create_chat(course,owner)["id"]
        with psycopg.connect(DSN) as conn:
            conn.execute("DELETE FROM public.courses WHERE id=%s",(course,))
            assert conn.execute("SELECT count(*) FROM public.saved_conversations WHERE id=%s",(second,)).fetchone()==(0,)
        print("Saved chat migration, owner isolation, RLS/grants, persistence, concurrency and deletion passed.")
    finally:
        close_pool()
        with psycopg.connect(DSN) as conn:
            conn.execute("DROP TABLE public.saved_conversations,public.courses")
            conn.execute("DROP ROLE anon, authenticated")

if __name__=="__main__":
    main()
