from contextlib import asynccontextmanager
import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from openai import APIError
from psycopg import OperationalError
from psycopg.errors import QueryCanceled
from psycopg_pool import PoolTimeout, TooManyRequests

from app.api.courses import router as courses_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.query import router as query_router
from app.api.study import router as study_router
from app.core_config import settings
from app.db.database import close_pool
from app.observability import RequestTelemetry, count_event
from app.reliability import (
    concurrency_limiter,
    emit_structured_log,
    metrics_registry,
    new_trace_id,
    tenant_user_id_var,
    trace_id_var,
)
from app.services.query_embedding_cache import query_cache


@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        close_pool()
        query_cache.clear()


app = FastAPI(
    lifespan=lifespan,
    title="CampusAI AI Service",
    version="0.3.0",
)

logging.getLogger("campusai.telemetry").setLevel(logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logging.getLogger("openai").setLevel(logging.WARNING)
logging.getLogger("uvicorn.access").disabled = True

concurrency_limiter.max_in_flight = max(1, int(settings.max_in_flight_requests))


@app.middleware("http")
async def reliability_middleware(request: Request, call_next):
    tid = new_trace_id(request.headers.get("x-trace-id"))
    token = trace_id_var.set(tid)
    tenant_tok = tenant_user_id_var.set(None)
    t0 = time.perf_counter()
    path = request.url.path
    skip_limit = path.startswith("/health") or path == "/metrics"

    if not skip_limit and not concurrency_limiter.try_acquire():
        lat_ms = (time.perf_counter() - t0) * 1000.0
        metrics_registry.record_request(path, 429, lat_ms)
        emit_structured_log(
            "http_shed_429",
            method=request.method,
            path=path,
            status_code=429,
            latency_ms=round(lat_ms, 3),
        )
        tenant_user_id_var.reset(tenant_tok)
        trace_id_var.reset(token)
        return JSONResponse(
            status_code=429,
            content={"detail": "Service overloaded; please retry."},
            headers={"Retry-After": "1", "X-Trace-ID": tid},
        )

    try:
        response = await call_next(request)
        status_code = response.status_code
        response.headers["X-Trace-ID"] = tid
        return response
    except Exception:
        status_code = 500
        raise
    finally:
        if not skip_limit:
            concurrency_limiter.release()
        lat_ms = (time.perf_counter() - t0) * 1000.0
        metrics_registry.record_request(path, status_code, lat_ms)
        if not skip_limit:
            emit_structured_log(
                "http_request",
                method=request.method,
                path=path,
                status_code=status_code,
                latency_ms=round(lat_ms, 3),
            )
        tenant_user_id_var.reset(tenant_tok)
        trace_id_var.reset(token)


app.add_middleware(RequestTelemetry)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        settings.frontend_url,
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID", "X-Trace-ID", "Retry-After"],
)

app.include_router(health_router)
app.include_router(courses_router)
app.include_router(documents_router)
app.include_router(query_router)
app.include_router(study_router)


@app.get("/")
def root():
    return {
        "service": "CampusAI AI Service",
        "version": "0.3.0",
        "status": "running",
    }


@app.exception_handler(PoolTimeout)
@app.exception_handler(TooManyRequests)
@app.exception_handler(OperationalError)
@app.exception_handler(QueryCanceled)
async def database_unavailable(request: Request, exc: Exception):
    count_event("database_unavailable")
    return JSONResponse(
        status_code=503,
        content={"detail": "Database temporarily unavailable. Try again shortly."},
    )


@app.exception_handler(APIError)
async def embedding_unavailable(request: Request, exc: Exception):
    count_event("embedding_unavailable")
    return JSONResponse(
        status_code=503,
        content={"detail": "Embedding service temporarily unavailable. Try again shortly."},
    )
