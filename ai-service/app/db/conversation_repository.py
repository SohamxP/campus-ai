"""Backend-only saved chat storage; authorization repeated in every SQL statement."""
from psycopg.types.json import Jsonb
from app.db.database import get_connection

MAX_CHATS = 25
MAX_SAVED_TURNS = 50


class ConversationConflict(Exception):
    pass


def available():
    with get_connection() as conn:
        return conn.execute("SELECT to_regclass('public.saved_conversations') IS NOT NULL").fetchone()[0]


def _summary(row):
    return {"id": str(row[0]), "title": row[1], "revision": row[2], "updated_at": row[3]}


def list_chats(course, owner):
    with get_connection() as conn:
        rows = conn.execute("""
            SELECT s.id,s.title,s.revision,s.updated_at
            FROM public.saved_conversations s JOIN public.courses c ON c.id=s.course_id
            WHERE s.course_id=%s AND c.user_id=%s
            ORDER BY s.updated_at DESC,s.id LIMIT 25
        """, (course,owner)).fetchall()
    return [_summary(row) for row in rows]


def create_chat(course, owner):
    with get_connection() as conn:
        # Serialize the per-course count check without holding a connection during AI work.
        if conn.execute("SELECT id FROM public.courses WHERE id=%s AND user_id=%s FOR UPDATE",
                        (course,owner)).fetchone() is None:
            return None
        if conn.execute("SELECT count(*) FROM public.saved_conversations WHERE course_id=%s",
                        (course,)).fetchone()[0] >= MAX_CHATS:
            raise ConversationConflict("Delete an old saved chat before creating another.")
        row = conn.execute("""
            INSERT INTO public.saved_conversations(course_id) VALUES (%s)
            RETURNING id,title,revision,updated_at
        """, (course,)).fetchone()
        return _summary(row)


def load_chat(course, owner, chat):
    with get_connection() as conn:
        row = conn.execute("""
            SELECT s.id,s.title,s.revision,s.updated_at,s.turns
            FROM public.saved_conversations s JOIN public.courses c ON c.id=s.course_id
            WHERE s.id=%s AND s.course_id=%s AND c.user_id=%s
        """, (chat,course,owner)).fetchone()
    return {**_summary(row), "turns":row[4]} if row else None


def append_turn(course, owner, chat, revision, reply):
    # Optimistic concurrency: no connection is retained while generating an answer.
    title = " ".join(reply["question"].split())[:120] or "New conversation"
    with get_connection() as conn:
        row = conn.execute("""
            UPDATE public.saved_conversations s
            SET turns=s.turns || %s::jsonb, revision=s.revision+1,
                title=CASE WHEN s.revision=0 THEN %s ELSE s.title END, updated_at=now()
            FROM public.courses c
            WHERE c.id=s.course_id AND c.user_id=%s AND s.course_id=%s AND s.id=%s
              AND s.revision=%s AND s.revision<50
            RETURNING s.id,s.title,s.revision,s.updated_at
        """, (Jsonb([reply]),title,owner,course,chat,revision)).fetchone()
        if row is None:
            raise ConversationConflict("Saved chat changed or was deleted. Reload it before continuing.")
        return _summary(row)


def delete_chat(course, owner, chat):
    with get_connection() as conn:
        row = conn.execute("""
            DELETE FROM public.saved_conversations s USING public.courses c
            WHERE c.id=s.course_id AND c.user_id=%s AND s.course_id=%s AND s.id=%s
            RETURNING s.id
        """, (owner,course,chat)).fetchone()
    return row is not None
