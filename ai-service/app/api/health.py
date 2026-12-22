from fastapi import APIRouter
from fastapi.responses import JSONResponse

from app.db.database import get_connection
from app.reliability import concurrency_limiter, metrics_registry, retrieval_cache

router = APIRouter(tags=["health"])


@router.get("/health")
def health():
    return {
        "status": "ok",
    }


@router.get("/health/ready")
def health_ready():
    try:
        with get_connection() as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
        return {"status": "ready"}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unavailable"})


@router.get("/metrics")
def metrics():
    snap = metrics_registry.snapshot()
    snap["in_flight"] = concurrency_limiter.in_flight
    snap["max_in_flight"] = concurrency_limiter.max_in_flight
    snap["cache"] = {
        "hits": retrieval_cache.hits,
        "misses": retrieval_cache.misses,
        "invalidations": retrieval_cache.invalidations,
    }
    return snap
