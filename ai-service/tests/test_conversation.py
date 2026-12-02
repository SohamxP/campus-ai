from unittest.mock import Mock
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.services.conversation_service import ConversationTurn, build_context, MAX_HISTORY_CHARS
from app.api import query
from app.services import generation_service
from app.auth.dependencies import get_current_user_id


def test_followup_and_new_topic():
    first = ConversationTurn(question="What is BFS?", answer="An earlier answer.")
    second = ConversationTurn(question="How does it work?",answer="More context",mode="followup")
    search, context, mode = build_context("What is its complexity?",[first,second])
    assert mode=="followup" and "BFS" in search and "complexity" in search
    assert "earlier answer" not in search and len(context)==2
    search, context, mode = build_context("Explain hash tables",[first,second])
    assert (search,context,mode)==("Explain hash tables",[],"standalone")
    new = ConversationTurn(question="Explain SQL joins",answer="Join",mode="standalone")
    search,context,mode=build_context("Give an example",[first,second,new])
    assert "SQL joins" in search and "BFS" not in search and len(context)==1


def test_bounds_and_explicit_mode():
    turns=[ConversationTurn(question="x"*2000,answer="a"*1500,mode="followup") for _ in range(8)]
    search,context,mode=build_context("z"*2000,turns,"followup")
    assert len(search)<=2000 and search.endswith("z"*2000)
    assert len(context)<=3 and sum(len(x["question"])+len(x["answer"])+40 for x in context)<=MAX_HISTORY_CHARS
    assert build_context("Why?",turns,"standalone")==("Why?",[],"standalone")
    assert build_context("Why?",[],"followup")==("Why?",[],"standalone")


def test_http_context_and_auth(monkeypatch):
    app=FastAPI();app.include_router(query.router)
    app.dependency_overrides[get_current_user_id]=lambda:"owner"
    client=TestClient(app);course=str(uuid4())
    authorize=Mock();monkeypatch.setattr(query,"require_course_owner",authorize)
    cache=Mock(return_value=[.1]);monkeypatch.setattr(query.query_cache,"get",cache)
    chunks=[{"chunk_id":"chunk","document_id":"doc","filename":"course.pdf","page_number":1,"content":"BFS uses a queue."}]
    retrieval=Mock(return_value=chunks)
    monkeypatch.setattr(query.settings,"enable_reranker",True)
    monkeypatch.setattr(query,"retrieve_reranked_chunks",retrieval)
    provider=Mock(return_value="A supported answer [Source 1]")
    monkeypatch.setattr(generation_service,"generate",provider)
    body={"course_id":course,"question":"How does it work?","history":[{"question":"What is BFS?","answer":"Prior unsupported claim"}]}
    response=client.post("/query/conversation",json=body)
    assert response.status_code==200 and response.json()["context_mode"]=="followup"
    authorize.assert_called_once_with(course,"owner")
    assert cache.call_args.args[0:2]==("owner",course) and "BFS" in cache.call_args.args[2]
    assert retrieval.call_args.kwargs["course_id"]==course
    prompt=provider.call_args.args[0]
    assert "NOT evidence" in prompt and "Prior unsupported claim" in prompt and "BFS uses a queue." in prompt
    assert provider.call_count==1 and response.json()["sources"][0]["chunk_id"]=="chunk"
    assert client.post("/query/conversation",json={**body,"history":body["history"]*4}).status_code==422
    authorize.side_effect=HTTPException(404,"Not found")
    assert client.post("/query/conversation",json=body).status_code==404
    assert provider.call_count==1
    authorize.side_effect=None;retrieval.return_value=[]
    assert client.post("/query/conversation",json=body).json()["sources"]==[]
    assert provider.call_count==1
