from unittest.mock import Mock
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.api import courses
from app.auth.dependencies import get_current_user_id

def test_dashboard_and_workspace_auth(monkeypatch):
    app=FastAPI();app.include_router(courses.router)
    overview=Mock(return_value={"courses":[],"metrics":{}})
    workspace=Mock(return_value=None)
    monkeypatch.setattr(courses,"course_overview",overview)
    monkeypatch.setattr(courses,"course_workspace",workspace)
    client=TestClient(app);course=str(uuid4())
    assert client.get("/courses/dashboard/overview").status_code==401
    overview.assert_not_called()
    app.dependency_overrides[get_current_user_id]=lambda:"owner"
    assert client.get("/courses/dashboard/overview").json()=={"courses":[],"metrics":{}}
    overview.assert_called_once_with("owner")
    assert client.get(f"/courses/{course}/workspace").status_code==404
    workspace.assert_called_once_with(course,"owner")
