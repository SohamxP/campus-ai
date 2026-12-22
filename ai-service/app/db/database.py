import psycopg

from app.core_config import settings
from app.reliability import tenant_user_id_var


def get_connection():
    conn = psycopg.connect(settings.database_url)
    if settings.enforce_db_rls:
        uid = tenant_user_id_var.get()
        if uid:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT set_config('app.current_user_id', %s, true)",
                    (uid,),
                )
    return conn
