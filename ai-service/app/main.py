from contextlib import asynccontextmanager

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from psycopg.errors import QueryCanceled
from psycopg_pool import PoolTimeout, TooManyRequests
from openai import APIError

from app.observability import RequestTelemetry, count_event
from fastapi.middleware.cors import CORSMiddleware

from app.api.courses import router as courses_router
from app.api.documents import router as documents_router
from app.api.health import router as health_router
from app.api.query import router as query_router
from app.api.study import router as study_router
from app.core_config import settings
from app.db.database import close_pool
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
    expose_headers=["X-Request-ID", "Retry-After"],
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
    return JSONResponse(status_code=503,content={"detail":"Database temporarily unavailable. Try again shortly."})


@app.exception_handler(APIError)
async def embedding_unavailable(request: Request, exc: Exception):
    count_event("embedding_unavailable")
    return JSONResponse(status_code=503,content={"detail":"Embedding service temporarily unavailable. Try again shortly."})
