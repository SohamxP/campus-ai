from uuid import uuid4
from unittest.mock import Mock
import pytest
from fastapi import HTTPException
from app.api import study

def test_flashcards_save_and_return(monkeypatch):
    course=uuid4()
    owner=Mock()
    monkeypatch.setattr(study,"require_course_owner",owner)
    monkeypatch.setattr(study,"get_course_chunks",lambda *a,**kw:[{"page_number":1,"content":"example"}])
    cards=[{"front":"Q","back":"A","topic":"T","source_page":1}]
    generate=Mock(return_value=cards)
    monkeypatch.setattr(study,"generate_flashcards",generate)
    save=Mock(return_value=[{"id":"saved",**cards[0]}])
    monkeypatch.setattr(study,"save_flashcards",save)
    assert study.create_flashcards(course,study.GenerateRequest(count=1),"owner")["flashcards"][0]["id"]=="saved"
    owner.assert_called_once_with(str(course),"owner")
    save.assert_called_once_with(str(course),cards)
    assert generate.call_args.args[-1]=="owner"

def test_failure_never_saves(monkeypatch):
    monkeypatch.setattr(study,"require_course_owner",Mock())
    monkeypatch.setattr(study,"get_course_chunks",lambda *a,**kw:[{"page_number":1,"content":"example"}])
    monkeypatch.setattr(study,"generate_flashcards",Mock(side_effect=HTTPException(429,"quota")))
    save=Mock()
    monkeypatch.setattr(study,"save_flashcards",save)
    with pytest.raises(HTTPException): study.create_flashcards(uuid4(),study.GenerateRequest(),"owner")
    save.assert_not_called()

def test_quiz_and_mastery_routes(monkeypatch):
    course=uuid4()
    question=uuid4()
    monkeypatch.setattr(study,"require_course_owner",Mock())
    monkeypatch.setattr(study,"get_quiz_question_course_id",lambda _id:str(course))
    result={"is_correct":True,"correct_answer":"Queue","explanation":"FIFO","topic":"Graphs"}
    monkeypatch.setattr(study,"submit_quiz_answer",Mock(return_value=result))
    assert study.answer_question(question,study.AnswerRequest(selected_answer="Queue"),"owner")==result
    mastery=[{"topic":"Graphs","attempts":1,"correct":1,"mastery_score":1.0}]
    monkeypatch.setattr(study,"get_mastery",Mock(return_value=mastery))
    assert study.mastery(course,"owner")=={"mastery":mastery}
