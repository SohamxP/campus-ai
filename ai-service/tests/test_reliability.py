from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import Mock
from uuid import uuid4
import json
import logging

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from psycopg import OperationalError
from app.services.admission import Admission
from app.observability import RequestTelemetry, stage
from app.db import retrieval_repository as retrieval
from app.services import embedding_service, reranker_service
from app.api import query, documents
from app.auth.dependencies import get_current_user_id


def test_admission_releases_and_bounds_concurrency():
    gate=Admission(2,1)
    release=Event()
    entered=Event()
    def hold():
        with gate.acquire("alice"):
            entered.set()
            assert release.wait(5)
    with ThreadPoolExecutor(max_workers=1) as pool:
        work=pool.submit(hold)
        try:
            assert entered.wait(5)
            with pytest.raises(HTTPException) as exc:
                with gate.acquire("alice"):
                    pass
            assert exc.value.status_code==429
            with gate.acquire("bob"):
                with pytest.raises(HTTPException):
                    with gate.acquire("charlie"):
                        pass
        finally:
            release.set()
        work.result()
    with pytest.raises(RuntimeError):
        with gate.acquire("alice"):
            raise RuntimeError("failure")
    assert gate.active==0 and not gate.users


def test_telemetry_uses_route_template_and_generated_id(caplog):
    app=FastAPI()
    app.add_middleware(RequestTelemetry)
    @app.get("/courses/{course}")
    def route(course:str):
        with stage("generation"):
            return {"ok":True}
    with caplog.at_level(logging.INFO,logger="campusai.telemetry"):
        response=TestClient(app).get("/courses/private-course?secret=private-query",headers={"X-Request-ID":"untrusted"})
    assert response.status_code==200
    rid=response.headers["x-request-id"]
    assert len(rid)==32 and rid!="untrusted"
    rows=[json.loads(r.message) for r in caplog.records if r.name=="campusai.telemetry"]
    assert any(x["event"]=="request" and x["route"]=="/courses/{course}" and x["request_id"]==rid for x in rows)
    assert any(x["event"]=="stage" and x["stage"]=="generation" and x["request_id"]==rid for x in rows)
    assert not any("private-course" in str(x) or "private-query" in str(x) for x in rows)


def test_reranker_failure_falls_back_without_second_retrieval(monkeypatch):
    chunks=[{"chunk_id":"a","content":"first"},{"chunk_id":"b","content":"second"}]
    hybrid=Mock(return_value=chunks)
    monkeypatch.setattr(retrieval,"retrieve_hybrid_chunks",hybrid)
    monkeypatch.setattr(reranker_service,"rerank_chunks",Mock(side_effect=RuntimeError("model failed")))
    assert retrieval.retrieve_reranked_chunks("course","question",[.1],limit=1)==chunks[:1]
    hybrid.assert_called_once()
    hybrid.side_effect=OperationalError("db failed")
    with pytest.raises(OperationalError):
        retrieval.retrieve_reranked_chunks("course","question",[.1],limit=1)


def test_openai_timeout_and_no_retry(monkeypatch):
    monkeypatch.setattr(embedding_service.settings,"openai_api_key","fake")
    client=Mock()
    monkeypatch.setattr(embedding_service,"OpenAI",client)
    embedding_service._embedding_client()
    assert client.call_args.kwargs["max_retries"]==0
    assert client.call_args.kwargs["timeout"]==embedding_service.settings.embedding_timeout_seconds


def test_http_overload_before_embedding(monkeypatch):
    app=FastAPI()
    app.include_router(query.router)
    app.dependency_overrides[get_current_user_id]=lambda:"student"
    monkeypatch.setattr(query,"require_course_owner",Mock())
    gate=Admission(1,1)
    monkeypatch.setattr(query,"ai_admission",gate)
    embed=Mock(side_effect=AssertionError("must not call provider"))
    monkeypatch.setattr(query.query_cache,"get",embed)
    with gate.acquire("other"):
        response=TestClient(app).post("/query/answer",json={"course_id":str(uuid4()),"question":"BFS?"})
    assert response.status_code==429 and response.headers["retry-after"]=="5"
    embed.assert_not_called()


def test_pdf_invalid_batch_never_commits(monkeypatch):
    monkeypatch.setattr(documents,"extract_pdf_pages",Mock(return_value=["page"]))
    monkeypatch.setattr(documents,"chunk_pdf_pages",Mock(return_value=[{"content":"data"}]))
    monkeypatch.setattr(documents,"create_embeddings",Mock(return_value=[]))
    insert=Mock()
    failed=Mock()
    monkeypatch.setattr(documents,"insert_chunks",insert)
    monkeypatch.setattr(documents,"mark_document_failed",failed)
    monkeypatch.setattr(documents,"mark_document_ready",Mock(side_effect=AssertionError("must not mark ready")))
    documents.process_document("doc","course",b"pdf")
    insert.assert_not_called()
    failed.assert_called_once_with("doc")


def test_database_failure_returns_sanitized_503(monkeypatch):
    from app.main import app
    monkeypatch.setattr(query,"require_course_owner",Mock(side_effect=OperationalError("private database details")))
    app.dependency_overrides[get_current_user_id]=lambda:"student"
    try:
        response=TestClient(app).post("/query/answer",json={"course_id":str(uuid4()),"question":"BFS?"})
        assert response.status_code==503
        assert "private database details" not in response.text
        assert response.headers["x-request-id"]
    finally:
        app.dependency_overrides.pop(get_current_user_id,None)
