"""Structured, low-cardinality telemetry; call sites never supply student content."""
from contextlib import contextmanager
from contextvars import ContextVar
import json
import logging
from time import perf_counter
from uuid import uuid4

logger = logging.getLogger("campusai.telemetry")
request_id = ContextVar("request_id", default=None)
STAGES = frozenset(("embedding","vector_search","keyword_search","reranking","generation","pdf_extraction","chunking","chunk_insert","course_overview","course_workspace"))
EVENTS = frozenset(("cache_hit","cache_miss","cache_disabled","reranker_fallback","admission_rejected","quota_rejected","pdf_failed","pdf_ready","document_status_failed","database_unavailable","embedding_unavailable"))


def emit(event, **fields):
    payload = {"event":event, **fields}
    rid = request_id.get()
    if rid:
        payload["request_id"] = rid
    logger.info(json.dumps(payload, separators=(",",":")))


def count_event(name):
    if name not in EVENTS:
        raise ValueError("Unknown metric event")
    emit(name)


@contextmanager
def stage(name):
    if name not in STAGES:
        raise ValueError("Unknown metric stage")
    started = perf_counter()
    outcome = "ok"
    try:
        yield
    except BaseException:
        outcome = "error"
        raise
    finally:
        emit("stage",stage=name,outcome=outcome,elapsed_ms=round((perf_counter()-started)*1000,2))


class RequestTelemetry:
    """ASGI middleware logs route templates rather than raw request URLs."""
    def __init__(self,app):
        self.app=app

    async def __call__(self,scope,receive,send):
        if scope["type"]!="http":
            return await self.app(scope,receive,send)
        rid=uuid4().hex
        token=request_id.set(rid)
        start=perf_counter()
        status=500
        finished=False

        def report():
            nonlocal finished
            if finished:
                return
            finished=True
            route=scope.get("route")
            template=getattr(route,"path",None) or "unmatched"
            method=scope.get("method")
            if method not in ("GET","POST","PATCH","PUT","DELETE","HEAD","OPTIONS"):
                method="OTHER"
            emit("request",route=template,method=method,status=status,
                 elapsed_ms=round((perf_counter()-start)*1000,2))

        async def wrapped(message):
            nonlocal status
            if message["type"]=="http.response.start":
                status=message["status"]
                message={**message,"headers":[*message.get("headers",[]),(b"x-request-id",rid.encode())]}
            await send(message)
            if message["type"]=="http.response.body" and not message.get("more_body",False):
                report()
        try:
            await self.app(scope,receive,wrapped)
        finally:
            report()
            request_id.reset(token)
