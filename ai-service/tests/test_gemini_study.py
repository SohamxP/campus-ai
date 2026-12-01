import json
from unittest.mock import Mock
import httpx
import pytest
from fastapi import HTTPException

from app.services import gemini_service as gemini, study_service as study

@pytest.fixture(autouse=True)
def config(monkeypatch):
    monkeypatch.setattr(gemini.settings,"gemini_api_key","fake-key")
    monkeypatch.setattr(gemini.settings,"gemini_free_tier_confirmed",True)
    monkeypatch.setattr(gemini.settings,"gemini_model",gemini.FREE_MODEL)
    monkeypatch.setattr(gemini,"budget",gemini.RequestBudget())

def response(text):
    return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":text}]}}]})

def test_one_request_and_key_header(monkeypatch):
    post=Mock(return_value=response("answer"))
    monkeypatch.setattr(gemini.httpx,"post",post)
    assert gemini.generate("prompt","owner") == "answer"
    post.assert_called_once()
    assert gemini.FREE_MODEL in post.call_args.args[0]
    assert post.call_args.kwargs["headers"]["x-goog-api-key"] == "fake-key"
    assert "fake-key" not in post.call_args.args[0]

def test_free_tier_confirmation_required(monkeypatch):
    monkeypatch.setattr(gemini.settings,"gemini_free_tier_confirmed",False)
    post=Mock()
    monkeypatch.setattr(gemini.httpx,"post",post)
    with pytest.raises(HTTPException) as exc: gemini.generate("prompt","owner")
    assert exc.value.status_code == 503
    post.assert_not_called()

def test_disallowed_model(monkeypatch):
    monkeypatch.setattr(gemini.settings,"gemini_model","gemini-pro")
    with pytest.raises(HTTPException) as exc: gemini.generate("prompt","owner")
    assert exc.value.status_code == 503

def test_quota_stops_without_retry(monkeypatch):
    post=Mock(return_value=httpx.Response(429))
    monkeypatch.setattr(gemini.httpx,"post",post)
    for user in ["owner","other"]:
        with pytest.raises(HTTPException) as exc: gemini.generate("prompt",user)
        assert exc.value.status_code == 429
    post.assert_called_once()

def test_per_user_and_global_limit(monkeypatch):
    monkeypatch.setattr(gemini.settings,"gemini_user_requests_per_day",1)
    monkeypatch.setattr(gemini.settings,"gemini_requests_per_day",2)
    monkeypatch.setattr(gemini.settings,"gemini_requests_per_minute",5)
    gemini.budget.reserve("a")
    with pytest.raises(HTTPException): gemini.budget.reserve("a")
    gemini.budget.reserve("b")
    with pytest.raises(HTTPException): gemini.budget.reserve("c")

CHUNKS=[{"page_number":7,"content":"Breadth-first search uses a FIFO queue. " * 4}]

def test_five_cards_one_call(monkeypatch):
    cards=[{"front":f"Question {i}","back":"A queue","topic":"Graphs","source_page":7} for i in range(5)]
    call=Mock(return_value=json.dumps({"flashcards":cards}))
    monkeypatch.setattr(study,"generate",call)
    assert study.generate_flashcards(CHUNKS,5,"owner")==cards
    call.assert_called_once()
    assert call.call_args.kwargs["schema"]["properties"]["flashcards"]["minItems"]==5

def test_quiz_validation(monkeypatch):
    q={"question":"Which structure?","options":["Stack","Queue","Tree","Heap"],"correct_answer":"Queue","explanation":"FIFO","topic":"Graphs","source_page":7}
    monkeypatch.setattr(study,"generate",Mock(return_value=json.dumps({"questions":[q]})))
    assert study.generate_quiz(CHUNKS,1,"owner")==[q]
    for bad in [{"source_page":99},{"correct_answer":"Other"},{"options":["Queue","Queue","Tree","Heap"]}]:
        monkeypatch.setattr(study,"generate",Mock(return_value=json.dumps({"questions":[{**q,**bad}]})))
        with pytest.raises(HTTPException) as exc: study.generate_quiz(CHUNKS,1,"owner")
        assert exc.value.status_code==502

def test_no_material_no_provider_call(monkeypatch):
    call=Mock()
    monkeypatch.setattr(study,"generate",call)
    with pytest.raises(HTTPException) as exc: study.generate_flashcards([],5,"owner")
    assert exc.value.status_code==400
    call.assert_not_called()
