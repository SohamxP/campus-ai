"""Bounded, lazy PostgreSQL connection pool with transaction-local RLS identity."""
from contextlib import contextmanager
from threading import Lock

import psycopg
from psycopg_pool import ConnectionPool

from app.core_config import settings
from app.reliability import tenant_user_id_var

_pool = None
_lock = Lock()


def _get_pool():
    global _pool
    with _lock:
        if _pool is None:
            # Disable prepared statements for compatibility with transaction-mode poolers.
            pool = ConnectionPool(
                conninfo=settings.database_url,
                min_size=0,
                max_size=settings.db_pool_max_size,
                max_waiting=16,
                timeout=10,
                max_idle=60,
                kwargs={"prepare_threshold": None, "connect_timeout": 5},
                check=ConnectionPool.check_connection,
                open=False,
            )
            pool.open()
            _pool = pool
        return _pool


@contextmanager
def _rls_scoped_connection(conn_ctx):
    uid = tenant_user_id_var.get() or ""
    with conn_ctx as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT set_config('app.current_user_id', %s, true)",
                (uid,),
            )
        try:
            yield conn
        finally:
            # Clear session-level GUC on return as defense-in-depth for pooled reuse.
            if not conn.closed and not conn.broken:
                try:
                    with conn.cursor() as cur:
                        cur.execute("SELECT set_config('app.current_user_id', '', false)")
                except psycopg.Error:
                    pass


def get_connection():
    if not settings.db_pool_enabled:
        conn_ctx = psycopg.connect(
            settings.database_url, prepare_threshold=None, connect_timeout=5
        )
    else:
        conn_ctx = _get_pool().connection()
    if settings.enforce_db_rls:
        return _rls_scoped_connection(conn_ctx)
    return conn_ctx


def close_pool():
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.close()
