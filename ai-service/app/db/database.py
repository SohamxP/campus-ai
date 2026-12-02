"""Bounded, lazy PostgreSQL connection pool with standard transaction semantics."""
from threading import Lock

import psycopg
from psycopg_pool import ConnectionPool

from app.core_config import settings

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


def get_connection():
    if not settings.db_pool_enabled:
        return psycopg.connect(settings.database_url, prepare_threshold=None, connect_timeout=5)
    return _get_pool().connection()


def close_pool():
    global _pool
    with _lock:
        pool, _pool = _pool, None
    if pool is not None:
        pool.close()
