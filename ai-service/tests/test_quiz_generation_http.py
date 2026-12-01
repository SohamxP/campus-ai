"""Exercise HTTP quiz generation through the real study service with a fake provider."""
import json
from unittest.mock import MagicMock, Mock
from uuid import uuid4

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api import study
from app.auth.dependencies import get_current_user_id
from app.services import study_service
from app.db import study_repository


@pytest.fixture
def quiz_api(monkeypatch):
    app = FastAPI()
    app.include_router(study.router)
    app.dependency_overrides[get_current_user_id] = lambda: "authenticated-owner"
    course = uuid4()
    chunks = [{
        "page_number": 7,
        "content": "Breadth-first search uses a FIFO queue and visits vertices by distance. " * 3,
    }]
    owner = Mock()
    monkeypatch.setattr(study, "require_course_owner", owner)
    monkeypatch.setattr(study, "get_course_chunks", Mock(return_value=chunks))
    monkeypatch.setattr(study, "get_course_topics", Mock(return_value=[]))
    # Use the actual repository serializer and insert path, but never a live database.
    conn = MagicMock()
    cur = conn.cursor.return_value.__enter__.return_value
    connection = MagicMock()
    connection.__enter__.return_value = conn
    monkeypatch.setattr(study_repository, "get_connection", lambda: connection)
    cur.fetchone.side_effect = [(uuid4(),) for _ in range(5)]
    return TestClient(app), course, owner, cur, conn


def test_quiz_http_generation_passes_authenticated_user_and_persists_batch(quiz_api, monkeypatch):
    client, course, owner, cur, conn = quiz_api
    questions = [
        {
            "question": f"Graph search concept {i}?",
            "options": ["Stack", "Queue", "Heap", "Tree"],
            "correct_answer": "Queue",
            "explanation": "Breadth-first search uses a FIFO queue.",
            "topic": "Graphs",
            "source_page": 7,
        }
        for i in range(5)
    ]
    provider = Mock(return_value=json.dumps({"questions": questions}))
    monkeypatch.setattr(study_service, "generate", provider)

    response = client.post(f"/courses/{course}/quiz/generate", json={"count": 5})

    assert response.status_code == 200
    saved = response.json()["questions"]
    assert len(saved) == 5
    assert all("id" in q and "correct_answer" not in q and "explanation" not in q for q in saved)
    assert saved[0]["question"] == questions[0]["question"]
    owner.assert_called_once_with(str(course), "authenticated-owner")
    provider.assert_called_once()
    assert provider.call_args.args[1] == "authenticated-owner"
    assert provider.call_args.kwargs["schema"]["properties"]["questions"]["minItems"] == 5
    assert cur.execute.call_count == 5
    conn.commit.assert_called_once()


def test_quiz_http_quota_failure_does_not_save(quiz_api, monkeypatch):
    client, course, owner, cur, conn = quiz_api
    provider = Mock(side_effect=HTTPException(429, "Gemini quota exhausted"))
    monkeypatch.setattr(study_service, "generate", provider)

    response = client.post(f"/courses/{course}/quiz/generate", json={"count": 5})

    assert response.status_code == 429
    assert response.json()["detail"] == "Gemini quota exhausted"
    provider.assert_called_once()
    cur.execute.assert_not_called()
    conn.commit.assert_not_called()


def test_quiz_http_denied_access_never_calls_provider(quiz_api, monkeypatch):
    client, course, owner, cur, conn = quiz_api
    owner.side_effect = HTTPException(404, "Course not found.")
    provider = Mock()
    monkeypatch.setattr(study_service, "generate", provider)

    response = client.post(f"/courses/{course}/quiz/generate", json={"count": 5})

    assert response.status_code == 404
    provider.assert_not_called()
    cur.execute.assert_not_called()
