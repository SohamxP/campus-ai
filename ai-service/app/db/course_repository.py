from app.db.database import get_connection


def create_course(
    user_id: str,
    name: str,
    code: str | None,
) -> dict:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO courses (
                    user_id,
                    name,
                    code
                )
                VALUES (%s, %s, %s)
                RETURNING id, user_id, name, code, created_at
                """,
                (
                    user_id,
                    name,
                    code,
                ),
            )

            row = cur.fetchone()

        conn.commit()

    return {
        "id": str(row[0]),
        "user_id": str(row[1]),
        "name": row[2],
        "code": row[3],
        "created_at": row[4],
    }


def list_courses(user_id: str) -> list[dict]:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    user_id,
                    name,
                    code,
                    created_at
                FROM courses
                WHERE user_id = %s
                ORDER BY created_at DESC
                """,
                (user_id,),
            )

            rows = cur.fetchall()

    return [
        {
            "id": str(row[0]),
            "user_id": str(row[1]),
            "name": row[2],
            "code": row[3],
            "created_at": row[4],
        }
        for row in rows
    ]


def get_course(course_id: str) -> dict | None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    id,
                    user_id,
                    name,
                    code,
                    created_at
                FROM courses
                WHERE id = %s
                """,
                (course_id,),
            )

            row = cur.fetchone()

    if row is None:
        return None

    return {
        "id": str(row[0]),
        "user_id": str(row[1]),
        "name": row[2],
        "code": row[3],
        "created_at": row[4],
    }


def delete_course(course_id: str) -> bool:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                DELETE FROM courses
                WHERE id = %s
                """,
                (course_id,),
            )

            deleted = cur.rowcount > 0

        conn.commit()

    return deleted

def update_course(course_id: str, user_id: str, name: str, code: str | None) -> dict | None:
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE courses SET name = %s, code = %s
                WHERE id = %s AND user_id = %s
                RETURNING id, user_id, name, code, created_at
                """,
                (name, code, course_id, user_id),
            )
            row = cur.fetchone()
        conn.commit()

    if row is None:
        return None
    return {
        "id": str(row[0]),
        "user_id": str(row[1]),
        "name": row[2],
        "code": row[3],
        "created_at": row[4],
    }


def course_overview(user_id: str) -> dict:
    """One owner-scoped statement; aggregate each relation separately to avoid join fan-out."""
    with get_connection() as conn:
        rows=conn.execute("""
            WITH owned AS (
                SELECT id,user_id,name,code,created_at FROM courses WHERE user_id=%s
            ), docs AS (
                SELECT d.course_id,count(*) AS total
                FROM documents d JOIN owned o ON o.id=d.course_id
                GROUP BY d.course_id
            ), mastery AS (
                SELECT m.course_id,sum(greatest(m.attempts,0)) AS attempts,
                       sum(greatest(m.correct,0)) AS correct
                FROM concept_mastery m JOIN owned o ON o.id=m.course_id
                GROUP BY m.course_id
            )
            SELECT o.id,o.user_id,o.name,o.code,o.created_at,
                   coalesce(d.total,0),coalesce(m.attempts,0),coalesce(m.correct,0)
            FROM owned o LEFT JOIN docs d ON d.course_id=o.id
            LEFT JOIN mastery m ON m.course_id=o.id
            ORDER BY o.created_at DESC,o.id
        """,(user_id,)).fetchall()
    courses=[]
    metrics={}
    for row in rows:
        course_id=str(row[0])
        courses.append({"id":course_id,"user_id":str(row[1]),"name":row[2],"code":row[3],"created_at":row[4]})
        attempts=int(row[6])
        # Match the frontend's weighted accuracy and JS half-up rounding for nonnegative values.
        accuracy=min(100,(200*int(row[7])+attempts)//(2*attempts)) if attempts else None
        metrics[course_id]={"documents":int(row[5]),"attempts":attempts,"accuracy":accuracy}
    return {"courses":courses,"metrics":metrics}


def course_workspace(course_id: str,user_id: str) -> dict | None:
    """One statement for owned course and its document metadata; no document text."""
    with get_connection() as conn:
        rows=conn.execute("""
            SELECT c.id,c.user_id,c.name,c.code,c.created_at,
                   d.id,d.course_id,d.filename,d.page_count,d.status,d.created_at
            FROM courses c LEFT JOIN documents d ON d.course_id=c.id
            WHERE c.id=%s AND c.user_id=%s
            ORDER BY d.created_at DESC NULLS LAST,d.id
        """,(course_id,user_id)).fetchall()
    if not rows:
        return None
    first=rows[0]
    return {"course":{"id":str(first[0]),"user_id":str(first[1]),"name":first[2],"code":first[3],"created_at":first[4]},
            "documents":[{"id":str(r[5]),"course_id":str(r[6]),"filename":r[7],
                          "page_count":r[8],"status":r[9],"created_at":r[10]}
                         for r in rows if r[5] is not None]}
