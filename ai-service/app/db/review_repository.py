"""Owner-scoped due-card queue and atomic review updates."""
from app.db.database import get_connection
from app.services.spaced_repetition import schedule_review


class ReviewConflict(Exception):
    pass


def review_available():
    with get_connection() as conn:
        return conn.execute("SELECT to_regclass('public.flashcard_review_state') IS NOT NULL").fetchone()[0]


def due_cards(course_id, user_id, limit=50):
    with get_connection() as conn:
        rows = conn.execute(
            """
            SELECT f.id, f.front, f.back, f.topic, f.source_page,
                   r.due_at, COALESCE(r.version, 0), count(*) OVER ()
            FROM public.flashcards f JOIN public.courses c ON c.id = f.course_id
            LEFT JOIN public.flashcard_review_state r ON r.flashcard_id = f.id
            WHERE f.course_id = %s AND c.user_id = %s
              AND (r.due_at IS NULL OR r.due_at <= now())
            ORDER BY r.due_at ASC NULLS LAST, f.created_at ASC, f.id
            LIMIT %s
            """, (course_id, user_id, limit)
        ).fetchall()
    return {"cards": [{"id":str(row[0]),"front":row[1],"back":row[2],"topic":row[3],
                       "source_page":row[4],"due_at":row[5],"version":row[6]}
                      for row in rows],
            "due_count": rows[0][7] if rows else 0}


def _state(row):
    if row is None:
        return None
    return dict(zip(("due_at","interval_minutes","ease","repetitions","lapses","version",
                     "last_rating","last_reviewed_at","last_request_id"),row))


def _response(state):
    return {k:v for k,v in state.items() if k != "last_request_id"}


def record_review(course_id, user_id, card_id, rating, expected_version, request_id):
    with get_connection() as conn:
        # Lock the existing flashcard row, including the first review where no state exists.
        card = conn.execute(
            """
            SELECT f.id FROM public.flashcards f JOIN public.courses c ON c.id = f.course_id
            WHERE f.id = %s AND f.course_id = %s AND c.user_id = %s
            FOR UPDATE OF f
            """, (card_id, course_id, user_id)
        ).fetchone()
        if card is None:
            return None
        previous = _state(conn.execute(
            """SELECT due_at, interval_minutes, ease, repetitions, lapses, version,
                      last_rating,last_reviewed_at,last_request_id
               FROM public.flashcard_review_state WHERE flashcard_id = %s""", (card_id,)
        ).fetchone())
        if previous and str(previous["last_request_id"]) == str(request_id):
            if previous["last_rating"] != rating or previous["version"] != expected_version + 1:
                raise ReviewConflict("Review request ID already used with different parameters")
            return _response(previous)
        if expected_version != (previous["version"] if previous else 0):
            raise ReviewConflict("Card changed in another session. Refresh due cards.")
        now = conn.execute("SELECT clock_timestamp()").fetchone()[0]
        if previous and previous["due_at"] > now:
            raise ReviewConflict("Card is not due yet. Refresh due cards.")
        state = schedule_review(previous, rating, now)
        conn.execute(
            """
            INSERT INTO public.flashcard_review_state
              (flashcard_id,due_at,interval_minutes,ease,repetitions,lapses,version,
               last_rating,last_reviewed_at,last_request_id)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            ON CONFLICT (flashcard_id) DO UPDATE SET
               due_at=EXCLUDED.due_at, interval_minutes=EXCLUDED.interval_minutes,
               ease=EXCLUDED.ease,repetitions=EXCLUDED.repetitions,lapses=EXCLUDED.lapses,
               version=EXCLUDED.version,last_rating=EXCLUDED.last_rating,
               last_reviewed_at=EXCLUDED.last_reviewed_at,last_request_id=EXCLUDED.last_request_id
            """, (card_id,state["due_at"],state["interval_minutes"],state["ease"],
                  state["repetitions"],state["lapses"],state["version"],rating,now,request_id)
        )
        return _response(state)
