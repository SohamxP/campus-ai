import json

from app.db.database import get_connection


def get_course_chunks(course_id: str, limit: int = 30) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    page_number,
                    content
                FROM document_chunks dc
                WHERE dc.course_id = %s
                  AND EXISTS (SELECT 1 FROM documents d WHERE d.id = dc.document_id AND d.status = 'ready')
                ORDER BY dc.page_number, dc.chunk_index, dc.id
                LIMIT %s
                """,
                (course_id, limit),
            )

            rows = cur.fetchall()

    return [
        {
            "page_number": row[0],
            "content": row[1],
        }
        for row in rows
    ]


def save_flashcards(
    course_id: str,
    flashcards: list[dict],
):
    saved = []
    with get_connection() as conn:
        with conn.cursor() as cur:
            for card in flashcards:
                cur.execute(
                    """
                    INSERT INTO flashcards (
                        course_id,
                        front,
                        back,
                        source_page,
                        topic
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        course_id,
                        card["front"],
                        card["back"],
                        card.get("source_page"),
                        card.get("topic"),
                    ),
                )
                saved.append({"id": str(cur.fetchone()[0]), **card})

        conn.commit()
    return saved


def list_flashcards(course_id: str) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    front,
                    back,
                    source_page,
                    topic
                FROM flashcards
                WHERE course_id = %s
                ORDER BY created_at DESC
                """,
                (course_id,),
            )

            rows = cur.fetchall()

    return [
        {
            "id": str(row[0]),
            "front": row[1],
            "back": row[2],
            "source_page": row[3],
            "topic": row[4],
        }
        for row in rows
    ]


def save_quiz_questions(
    course_id: str,
    questions: list[dict],
):
    saved = []

    with get_connection() as conn:
        with conn.cursor() as cur:
            for item in questions:
                cur.execute(
                    """
                    INSERT INTO quiz_questions (
                        course_id,
                        question,
                        options,
                        correct_answer,
                        explanation,
                        source_page,
                        topic
                    )
                    VALUES (%s, %s, %s::jsonb, %s, %s, %s, %s)
                    RETURNING id
                    """,
                    (
                        course_id,
                        item["question"],
                        json.dumps(item["options"]),
                        item["correct_answer"],
                        item.get("explanation"),
                        item.get("source_page"),
                        item.get("topic"),
                    ),
                )

                question_id = cur.fetchone()[0]

                saved.append({
                    "id": str(question_id),
                    **{k: v for k, v in item.items() if k not in ("correct_answer", "explanation")},
                })

        conn.commit()

    return saved


def list_quiz_questions(course_id: str) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    question,
                    options,
                    explanation,
                    source_page,
                    topic
                FROM quiz_questions
                WHERE course_id = %s
                ORDER BY created_at DESC
                """,
                (course_id,),
            )

            rows = cur.fetchall()

    return [
        {
            "id": str(row[0]),
            "question": row[1],
            "options": row[2],
            "source_page": row[4],
            "topic": row[5],
        }
        for row in rows
    ]


def submit_quiz_answer(
    question_id: str,
    selected_answer: str,
) -> dict:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    course_id,
                    correct_answer,
                    explanation,
                    topic,
                    options
                FROM quiz_questions
                WHERE id = %s
                """,
                (question_id,),
            )

            row = cur.fetchone()

            if row is None:
                return None

            course_id = str(row[0])
            correct_answer = row[1]
            explanation = row[2]
            topic = row[3] or "General"
            if selected_answer not in row[4]:
                raise ValueError("Invalid answer option")

            is_correct = selected_answer == correct_answer

            cur.execute(
                """
                INSERT INTO quiz_attempts (
                    question_id,
                    selected_answer,
                    is_correct
                )
                VALUES (%s, %s, %s)
                """,
                (
                    question_id,
                    selected_answer,
                    is_correct,
                ),
            )

            cur.execute(
                """
                INSERT INTO concept_mastery (
                    course_id,
                    topic,
                    attempts,
                    correct,
                    mastery_score
                )
                VALUES (
                    %s,
                    %s,
                    1,
                    %s,
                    %s
                )
                ON CONFLICT (course_id, topic)
                DO UPDATE SET
                    attempts = concept_mastery.attempts + 1,
                    correct = concept_mastery.correct + EXCLUDED.correct,
                    mastery_score =
                        (
                            concept_mastery.correct
                            + EXCLUDED.correct
                        )::double precision
                        /
                        (
                            concept_mastery.attempts + 1
                        ),
                    updated_at = now()
                """,
                (
                    course_id,
                    topic,
                    1 if is_correct else 0,
                    1.0 if is_correct else 0.0,
                ),
            )

        conn.commit()

    return {
        "is_correct": is_correct,
        "correct_answer": correct_answer,
        "explanation": explanation,
        "topic": topic,
    }


def get_mastery(course_id: str) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    topic,
                    attempts,
                    correct,
                    mastery_score
                FROM concept_mastery
                WHERE course_id = %s
                ORDER BY mastery_score ASC, attempts DESC
                """,
                (course_id,),
            )

            rows = cur.fetchall()

    return [
        {
            "topic": row[0],
            "attempts": row[1],
            "correct": row[2],
            "mastery_score": float(row[3]),
        }
        for row in rows
    ]


def get_course_topics(course_id: str) -> list[str]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT name
                FROM course_topics
                WHERE course_id = %s
                ORDER BY name
                LIMIT 64
                """,
                (course_id,),
            )
            rows = cur.fetchall()
            if rows:
                return [row[0] for row in rows]

            # Courses without curated topics learn from already-saved grounded study items.
            # Prefer frequently observed labels, then a deterministic name tie-break.
            cur.execute(
                """
                SELECT min(topic) AS label
                FROM (
                    SELECT topic FROM quiz_questions WHERE course_id = %s
                    UNION ALL
                    SELECT topic FROM flashcards WHERE course_id = %s
                ) AS learned
                WHERE topic IS NOT NULL AND btrim(topic) <> ''
                GROUP BY lower(btrim(topic))
                ORDER BY count(*) DESC, lower(btrim(topic)), min(topic)
                LIMIT 64
                """,
                (course_id, course_id),
            )
            rows = cur.fetchall()

    return [row[0] for row in rows]


def get_quiz_question_course_id(
    question_id: str,
) -> str | None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT course_id
                FROM quiz_questions
                WHERE id = %s
                """,
                (question_id,),
            )

            row = cur.fetchone()

    return str(row[0]) if row else None


def get_adaptive_history(course_id: str) -> list[dict]:
    """First attempts only (retries may follow revealed answers), newest 12 per topic."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                WITH first_attempt AS (
                    SELECT DISTINCT ON (q.id) q.id, btrim(q.topic) AS topic,
                        a.is_correct, a.created_at, a.id AS attempt_id
                    FROM quiz_questions q
                    JOIN quiz_attempts a ON a.question_id = q.id
                    WHERE q.course_id = %s AND q.topic IS NOT NULL AND btrim(q.topic) <> ''
                    ORDER BY q.id, a.created_at, a.id
                ), ranked AS (
                    SELECT *, row_number() OVER (
                        PARTITION BY lower(topic) ORDER BY created_at DESC, attempt_id DESC
                    ) AS rn
                    FROM first_attempt
                )
                SELECT topic, is_correct, created_at
                FROM ranked WHERE rn <= 12
                ORDER BY lower(topic), created_at DESC, attempt_id DESC
                LIMIT 768
                """,
                (course_id,),
            )
            rows = cur.fetchall()
    grouped = {}
    for topic, correct, created_at in rows:
        key = " ".join(topic.casefold().split())
        item = grouped.setdefault(key, {"topic": topic, "attempts": []})
        if len(item["attempts"]) < 12:
            item["attempts"].append({"is_correct": correct, "created_at": created_at})
    return list(grouped.values())


def get_topic_chunks(course_id: str, topics: list[str], per_topic: int = 3) -> dict:
    """Use existing FTS index, only ready chunks, no new embedding requests."""
    if not topics:
        return {}
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.topic, c.id, c.page_number, c.content
                FROM unnest(%s::text[]) AS t(topic)
                CROSS JOIN LATERAL (
                    SELECT dc.id, dc.page_number, dc.content
                    FROM document_chunks dc
                    JOIN documents d ON d.id = dc.document_id AND d.course_id = dc.course_id
                    WHERE dc.course_id = %s AND d.status = 'ready'
                      AND length(btrim(dc.content)) > 80
                      AND numnode(plainto_tsquery('english', t.topic)) > 0
                      AND to_tsvector('english', dc.content) @@ plainto_tsquery('english', t.topic)
                    ORDER BY ts_rank(to_tsvector('english', dc.content),
                                     plainto_tsquery('english', t.topic)) DESC, dc.id
                    LIMIT %s
                ) c
                """,
                (topics, course_id, per_topic),
            )
            rows = cur.fetchall()
    grouped = {}
    for topic, chunk_id, page, content in rows:
        grouped.setdefault(topic, []).append({"chunk_id": str(chunk_id), "page_number": page, "content": content})
    return grouped
