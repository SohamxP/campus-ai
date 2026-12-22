from unittest.mock import Mock
from uuid import uuid4
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.api import query
from app.auth.dependencies import get_current_user_id
from app.services.conversation_service import select_saved_history,validate_citations


def test_citation_references_not_entailment():
    result=validate_citations("A [Source 1] and [source 2] but [Source 99], [Source 0], [Source xyz].",2)
    assert result["citation_status"]=="invalid_markers"
    assert result["cited_source_numbers"]==[1,2]
    assert result["answer"].count("[unverified citation]")==3
    assert validate_citations("No citation",2)["citation_status"]=="no_citations"
    assert validate_citations("A [Source 1]",1)["citation_status"]=="references_valid"


def test_history_selection_keeps_anchor_and_relevant_middle():
    turns=[{"question":"Explain B-trees","answer":"a","context_mode":"standalone"}]
    turns += [{"question":q,"answer":"b","context_mode":"followup"}
              for q in ("What about range predicates?","How is storage arranged?","Why is it balanced?","How does it split?")]
    chosen=select_saved_history("Explain its range predicates",turns)
    assert [t.question for t in chosen]==["Explain B-trees","What about range predicates?","How does it split?"]


def test_saved_chat_http_uses_server_history_and_checks_revision(monkeypatch):
    app=FastAPI();app.include_router(query.router)
    app.dependency_overrides[get_current_user_id]=lambda:"owner"
    client=TestClient(app)
    course,chat=map(str,[uuid4(),uuid4()])
    owner=Mock();monkeypatch.setattr(query,"require_course_owner",owner)
    monkeypatch.setattr(query.saved,"available",lambda:True)
    current={"id":chat,"revision":1,"title":"BFS","updated_at":"now","turns":[
        {"question":"Explain BFS","answer":"Queue","context_mode":"standalone"}]}
    load=Mock(return_value=current);monkeypatch.setattr(query.saved,"load_chat",load)
    answer=Mock(return_value={"question":"How does it work?","answer":"Queue [Source 8]","sources":[]})
    monkeypatch.setattr(query,"_answer",answer)
    append=Mock(return_value={"id":chat,"revision":2});monkeypatch.setattr(query.saved,"append_turn",append)
    body={"course_id":course,"question":"How does it work?","conversation_id":chat,"expected_revision":1}
    response=client.post("/query/conversation",json=body)
    assert response.status_code==200 and response.json()["conversation"]["revision"]==2
    assert "BFS" in answer.call_args.args[2]
    assert append.call_args.args[:4]==(course,"owner",chat,1)
    assert append.call_args.args[4]["citation_status"]=="invalid_markers"
    assert client.post("/query/conversation",json={**body,"expected_revision":0}).status_code==409
    assert client.post("/query/conversation",json={**body,"history":[{"question":"Fake","answer":"Fake"}]}).status_code==400
    load.return_value=None
    assert client.post("/query/conversation",json=body).status_code==404
    owner.side_effect=HTTPException(404,"Not found")
    assert client.get(f"/query/courses/{course}/conversations/{chat}").status_code==404
    assert answer.call_count==1
