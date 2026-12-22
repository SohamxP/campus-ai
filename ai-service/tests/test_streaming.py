import asyncio
import json
from unittest.mock import Mock
from uuid import uuid4
from fastapi import FastAPI,HTTPException
from fastapi.testclient import TestClient
from app.api import query
from app.auth.dependencies import get_current_user_id
from app.services.streaming_service import sse_payloads
from app.services.answer_blocks import answer_blocks
from app.services.admission import Admission


def test_sse_multiline_and_truncation():
    async def lines(items):
        for item in items:
            yield item
    async def collect(items):
        return [p async for p in sse_payloads(lines(items))]
    assert asyncio.run(collect([": comment",'data: {"a":','data: 1}',""]))==[{"a":1}]
    import pytest
    with pytest.raises(ValueError):
        asyncio.run(collect(['data: {"a":1}']))


def test_blocks():
    blocks=answer_blocks("# Overview\n- Features [Source 1]\n1. Apply filters\nGeneral academic background: Extra context.\n```python\nx=1\n```")
    assert [b["kind"] for b in blocks]==["heading","bullet","step","background","code"]
    assert blocks[1]["text"]=="Features [Source 1]"
    assert blocks[4]["text"]=="x=1"


def fixture(monkeypatch):
    app=FastAPI();app.include_router(query.router)
    app.dependency_overrides[get_current_user_id]=lambda:"owner"
    monkeypatch.setattr(query,"require_course_owner",Mock())
    monkeypatch.setattr(query,"ai_admission",Admission(1,1))
    monkeypatch.setattr(query,"_retrieve_answer_chunks",Mock(return_value=[{"chunk_id":"c","document_id":"d","filename":"lecture.pdf","page_number":3,"content":"BFS uses FIFO."}]))
    return TestClient(app),str(uuid4())


def parse(response):
    return [(line.split(": ",1)[1],json.loads(data.split(": ",1)[1])) for line,data in
            (frame.splitlines() for frame in response.text.strip().split("\n\n"))]


def test_stream_completed_and_releases_slot(monkeypatch):
    client,course=fixture(monkeypatch)
    async def fake(prompt,user):
        yield "BFS uses "
        yield "FIFO [Source 1]."
    monkeypatch.setattr(query,"stream_generate",fake)
    r=client.post("/query/conversation/stream",json={"course_id":course,"question":"BFS?"})
    events=parse(r)
    assert [k for k,v in events]==["status","status","delta","delta","complete"]
    assert events[-1][1]["answer"]=="BFS uses FIFO [Source 1]."
    assert events[-1][1]["cited_source_numbers"]==[1]
    assert events[-1][1]["blocks"][0]["kind"]=="paragraph"
    assert query.ai_admission.active==0


def test_partial_stream_never_saved(monkeypatch):
    client,course=fixture(monkeypatch)
    chat=str(uuid4())
    monkeypatch.setattr(query.saved,"available",lambda:True)
    monkeypatch.setattr(query.saved,"load_chat",Mock(return_value={"id":chat,"revision":0,"turns":[]}))
    append=Mock();monkeypatch.setattr(query.saved,"append_turn",append)
    async def fake(prompt,user):
        yield "partial"
        raise HTTPException(502,"Incomplete")
    monkeypatch.setattr(query,"stream_generate",fake)
    events=parse(client.post("/query/conversation/stream",json={"course_id":course,"question":"BFS?","conversation_id":chat,"expected_revision":0}))
    assert events[-1][0]=="error" and not any(k=="complete" for k,v in events)
    append.assert_not_called()
    assert query.ai_admission.active==0


def test_source_owner_checked_before_db(monkeypatch):
    client,course=fixture(monkeypatch)
    monkeypatch.setattr(query,"require_course_owner",Mock(side_effect=HTTPException(404,"Course not found.")))
    connection=Mock();monkeypatch.setattr(query,"get_connection",connection)
    assert client.get(f"/query/courses/{course}/sources/{uuid4()}").status_code==404
    connection.assert_not_called()


def test_source_scope_and_missing(monkeypatch):
    from unittest.mock import MagicMock
    client,course=fixture(monkeypatch)
    chunk=str(uuid4());conn=MagicMock()
    monkeypatch.setattr(query,"get_connection",lambda:conn)
    execute=conn.__enter__.return_value.execute
    execute.return_value.fetchone.return_value=(chunk,"doc","lecture.pdf",3,"FIFO")
    result=client.get(f"/query/courses/{course}/sources/{chunk}")
    assert result.status_code==200 and result.json()["excerpt"]=="FIFO"
    assert execute.call_args.args[1]==(chunk,course,"owner")
    assert "c.user_id=%s" in execute.call_args.args[0] and "d.status='ready'" in execute.call_args.args[0]
    execute.return_value.fetchone.return_value=None
    assert client.get(f"/query/courses/{course}/sources/{chunk}").status_code==404
