from datetime import datetime, timedelta, timezone
from collections import Counter
from unittest.mock import Mock
from uuid import uuid4
import json

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.services.adaptive_learning import profile_topics, allocate_questions, restrict_plan, meets_plan
from app.api import study
from app.auth.dependencies import get_current_user_id
from app.services import study_service

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def history(topic, values, age=0):
    return {"topic": topic, "attempts": [
        {"is_correct": v, "created_at": NOW - timedelta(days=age+i)} for i,v in enumerate(values)
    ]}


def test_recent_weight_and_minimum_evidence():
    profiles = profile_topics([history("improving", [True]*4+[False]*4),
                               history("declining", [False]*4+[True]*4),
                               history("one miss", [False])], NOW)
    p = {x["topic"]: x for x in profiles}
    assert p["improving"]["estimated_mastery"] > p["declining"]["estimated_mastery"]
    assert p["one miss"]["level"] == "insufficient_evidence"
    plan = allocate_questions(profiles, 5)
    assert all(x["topic"] != "one miss" for x in plan["focus"])
    assert sum(x["count"] for x in plan["focus"]) + plan["general_count"] == 5


def test_allocation_weak_topic_and_review():
    profiles = profile_topics([history("TCP", [False]*8), history("DNS", [True]*8, 8)], NOW)
    p = {x["topic"]: x for x in profiles}
    assert p["TCP"]["difficulty"] == "fundamentals"
    assert p["DNS"]["review_due"]
    assert p["DNS"]["difficulty"] == "application"
    plan = allocate_questions(profiles, 10)
    slots = {x["topic"]: x["count"] for x in plan["focus"]}
    assert slots["TCP"] > slots["DNS"]
    assert plan["general_count"] == 2
    for count in range(1,16):
        x = allocate_questions(profiles, count)
        assert sum(i["count"] for i in x["focus"]) + x["general_count"] == count
        if count >= 2:
            assert x["general_count"] >= 1


def test_cold_start_and_missing_sources():
    assert allocate_questions([], 5) == {"focus": [], "general_count": 5}
    plan = {"focus": [{"topic":"TCP","count":3,"difficulty":"fundamentals"}], "general_count":2}
    assert restrict_plan(plan, set()) == {"focus": [], "general_count":5}
    assert meets_plan([{"topic":"tcp"}]*3, plan)
    assert not meets_plan([{"topic":"DNS"}]*5, plan)


def test_adaptive_http_real_generation_and_authorization(monkeypatch):
    app = FastAPI()
    app.include_router(study.router)
    app.dependency_overrides[get_current_user_id] = lambda: "owner"
    client = TestClient(app)
    course = str(uuid4())
    owner = Mock()
    monkeypatch.setattr(study, "require_course_owner", owner)
    chunks = [{"page_number":1,"content":"TCP uses sequence numbers and acknowledges data for reliable delivery. "*3}]
    monkeypatch.setattr(study, "get_course_chunks", Mock(return_value=chunks))
    monkeypatch.setattr(study, "get_adaptive_history", Mock(return_value=[history("TCP",[False]*8)]))
    monkeypatch.setattr(study, "get_topic_chunks", Mock(return_value={"TCP":chunks}))
    monkeypatch.setattr(study, "get_course_topics", Mock(return_value=["TCP"]))
    save = Mock(side_effect=lambda course, qs: [{"id":str(i), **{k:v for k,v in q.items() if k not in ("correct_answer","explanation")}} for i,q in enumerate(qs)])
    monkeypatch.setattr(study, "save_quiz_questions", save)
    questions = [{"question":f"TCP question {i}?", "options":["A","B","C","D"], "correct_answer":"A", "explanation":"Explanation", "topic":"TCP", "source_page":1} for i in range(5)]
    provider = Mock(return_value=json.dumps({"questions":questions}))
    monkeypatch.setattr(study_service, "generate", provider)
    response = client.post(f"/courses/{course}/quiz/adaptive", json={"count":5})
    assert response.status_code == 200
    assert response.json()["personalized"]
    assert response.json()["plan"]["focus"][0]["topic"] == "TCP"
    assert len(response.json()["questions"]) == 5
    assert all("correct_answer" not in q for q in response.json()["questions"])
    provider.assert_called_once()
    assert "ADAPTIVE PLAN" in provider.call_args.args[0]
    assert "estimated_mastery" not in provider.call_args.args[0]
    save.assert_called_once()
    for q in questions:
        q["topic"] = "Other"
    provider.return_value = json.dumps({"questions":questions})
    response = client.post(f"/courses/{course}/quiz/adaptive", json={"count":5})
    assert response.status_code == 502
    assert save.call_count == 1
    owner.side_effect = HTTPException(404,"Not found")
    assert client.get(f"/courses/{course}/study-plan").status_code == 404
    assert client.post(f"/courses/{course}/quiz/adaptive",json={"count":5}).status_code == 404
    assert provider.call_count == 2
