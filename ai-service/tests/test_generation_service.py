import pytest
from fastapi import HTTPException
from app.services import generation_service

def test_grounded_prompt(monkeypatch):
    captured = {}
    def fake(prompt, user_id, **kwargs):
        captured.update(prompt=prompt, user=user_id, kwargs=kwargs)
        return "Explanation [Source 1]"
    monkeypatch.setattr(generation_service, "generate", fake)
    assert generation_service.generate_grounded_answer("What is BFS?", [{"filename":"lecture.pdf","page_number":3,"content":"BFS uses a queue."}], "owner") == "Explanation [Source 1]"
    assert "lecture.pdf" in captured["prompt"] and "Page: 3" in captured["prompt"]
    assert captured["user"] == "owner"

def test_provider_failure_not_silently_replaced(monkeypatch):
    def fail(*args, **kwargs):
        raise HTTPException(429, "quota")
    monkeypatch.setattr(generation_service, "generate", fail)
    with pytest.raises(HTTPException) as exc:
        generation_service.generate_grounded_answer("Q", [{"filename":"f","page_number":1,"content":"text"}], "owner")
    assert exc.value.status_code == 429
