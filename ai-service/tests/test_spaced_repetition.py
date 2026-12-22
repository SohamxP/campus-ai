from datetime import datetime, timezone
from uuid import uuid4
from unittest.mock import Mock

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from app.services.spaced_repetition import schedule_review, DAY, MAX_INTERVAL
from app.api import study
from app.auth.dependencies import get_current_user_id
from app.db.review_repository import ReviewConflict

NOW=datetime(2026,1,1,tzinfo=timezone.utc)

def test_initial_ratings_and_repeated_good():
    assert schedule_review(None,"again",NOW)["interval_minutes"]==10
    assert schedule_review(None,"hard",NOW)["interval_minutes"]==DAY
    first=schedule_review(None,"good",NOW)
    assert first["interval_minutes"]==DAY
    second=schedule_review(first,"good",first["due_at"])
    assert second["interval_minutes"]==3*DAY
    assert schedule_review(second,"good",second["due_at"])["interval_minutes"]>second["interval_minutes"]
    assert schedule_review(None,"easy",NOW)["interval_minutes"]==4*DAY

def test_lapse_and_bounds():
    state=schedule_review(None,"easy",NOW)
    for _ in range(100):
        state=schedule_review(state,"easy",NOW)
    assert state["interval_minutes"]==MAX_INTERVAL and state["ease"]==3
    for _ in range(20):
        state=schedule_review(state,"again",NOW)
    assert state["ease"]==1.3 and state["repetitions"]==0 and state["lapses"]==20
    with pytest.raises(ValueError):
        schedule_review(state,"invalid",NOW)

def test_review_http_owner_validation_and_conflict(monkeypatch):
    app=FastAPI();app.include_router(study.router)
    app.dependency_overrides[get_current_user_id]=lambda:"owner"
    client=TestClient(app)
    course,card,request=map(str,[uuid4(),uuid4(),uuid4()])
    path=f"/courses/{course}/flashcards/{card}/review"
    owner=Mock();monkeypatch.setattr(study,"require_course_owner",owner)
    monkeypatch.setattr(study,"review_available",lambda:True)
    due=Mock(return_value={"cards":[],"due_count":0})
    monkeypatch.setattr(study,"due_cards",due)
    record=Mock(return_value=schedule_review(None,"good",NOW))
    monkeypatch.setattr(study,"record_review",record)
    body={"rating":"good","expected_version":0,"request_id":request}
    assert client.get(f"/courses/{course}/flashcards/due").status_code==200
    due.assert_called_once_with(course,"owner")
    assert client.post(path,json=body).status_code==200
    record.assert_called_once_with(course,"owner",card,"good",0,request)
    assert client.post(path,json={**body,"rating":"invalid"}).status_code==422
    record.side_effect=ReviewConflict("Refresh due cards")
    assert client.post(path,json=body).status_code==409
    owner.side_effect=HTTPException(404,"Not found")
    assert client.post(path,json=body).status_code==404
    assert record.call_count==2
