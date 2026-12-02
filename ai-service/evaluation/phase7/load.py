"""In-process HTTP workload with real application routes, simulated dependencies.
No production network, credentials, database, or paid model calls.
"""
import asyncio
from collections import Counter
import json
import logging
import math
import os
from pathlib import Path
from statistics import median
from threading import Lock
from time import perf_counter,sleep
from unittest.mock import patch
from uuid import NAMESPACE_URL,uuid5

import anyio
import httpx

COURSE=str(uuid5(NAMESPACE_URL,"campusai-phase7-fixture"))
USERS=(1,4,10,25,50)
WAVES=3
PROVIDER_SECONDS=.10
CHUNKS=[{"chunk_id":"fixture","document_id":"fixture-doc","filename":"algorithms.pdf",
         "page_number":1,"content":"Breadth-first search uses a FIFO queue."}]


def percentile(values,p):
    if not values:
        return None
    values=sorted(values)
    return round(values[max(0,math.ceil(len(values)*p)-1)],2)


def summarize(rows,elapsed):
    status=Counter(r["status"] for r in rows)
    success=[r["ms"] for r in rows if r["status"]==200]
    rejected=[r["ms"] for r in rows if r["status"]==429]
    return {"requests":len(rows),"success":status[200],"rejected":status[429],
            "unexpected":sum(v for k,v in status.items() if k not in (200,429)),
            "throughput_success_per_s":round(len(success)/elapsed,2),
            "success_p50_ms":round(median(success),2) if success else None,
            "success_p95_ms":percentile(success,.95),"success_p99_ms":percentile(success,.99),
            "rejected_p95_ms":percentile(rejected,.95),"elapsed_s":round(elapsed,3)}


async def run():
    # Override before importing application configuration.
    os.environ.update(SUPABASE_URL="https://example.invalid",SUPABASE_ANON_KEY="fixture",
                      DATABASE_URL="postgresql://fixture:fixture@127.0.0.1:1/fixture",
                      EMBEDDING_PROVIDER="local",OPENAI_API_KEY="",GEMINI_API_KEY="fixture",
                      GEMINI_FREE_TIER_CONFIRMED="true",GEMINI_MODEL="gemini-3.5-flash-lite",
                      GEMINI_REQUESTS_PER_MINUTE="60",GEMINI_REQUESTS_PER_DAY="1000",
                      GEMINI_USER_REQUESTS_PER_DAY="1000")
    from fastapi import Header
    from app.main import app
    from app.api import query
    from app.auth.dependencies import get_current_user_id
    from app.services.admission import Admission
    from app.services import gemini_service
    from app.core_config import settings
    from app.services.query_embedding_cache import QueryEmbeddingCache
    from psycopg import OperationalError

    logging.getLogger("campusai.telemetry").setLevel(logging.WARNING)
    limiter=anyio.to_thread.current_default_thread_limiter()
    old_tokens=limiter.total_tokens
    limiter.total_tokens=64
    gate=Admission(4,1)
    lock=Lock()
    provider={"active":0,"peak":0,"calls":0,"fault":None}

    def fake_auth(x_fixture_user:str=Header(...)):
        return x_fixture_user

    def fake_owner(course,user):
        assert course==COURSE and user.startswith("fixture-")

    def fake_retrieve(**kwargs):
        assert kwargs["course_id"]==COURSE
        if provider["fault"]=="database":
            raise OperationalError("fixture private error")
        if provider["fault"]=="empty":
            return []
        return CHUNKS

    def fake_embed(_):
        return [.1]*settings.embedding_dimensions

    def fake_post(*args,**kwargs):
        assert args[0].startswith("https://generativelanguage.googleapis.com/")
        with lock:
            provider["calls"]+=1
            provider["active"]+=1
            provider["peak"]=max(provider["peak"],provider["active"])
        try:
            fault=provider["fault"]
            if fault=="network":
                raise httpx.ConnectError("fixture private error")
            if fault=="quota":
                return httpx.Response(429)
            if fault=="invalid":
                return httpx.Response(200,json={"candidates":[]})
            sleep(PROVIDER_SECONDS)
            return httpx.Response(200,json={"candidates":[{"finishReason":"STOP","content":{"parts":[{"text":"BFS uses a FIFO queue. [Source 1]"}]}}]})
        finally:
            with lock:
                provider["active"]-=1

    async def ask(client,user):
        start=perf_counter()
        result=await client.post("/query/conversation",headers={"X-Fixture-User":user},
                 json={"course_id":COURSE,"question":"What data structure does BFS use?"})
        return {"status":result.status_code,"ms":(perf_counter()-start)*1000,
                "retry_after":result.headers.get("retry-after"),"body":result.json(),
                "request_id":result.headers.get("x-request-id")}

    report={"workload":"in-process ASGI; mock auth/retrieval/embedding; real generation adapter with simulated HTTP provider",
            "provider_delay_ms":PROVIDER_SECONDS*1000,"waves":WAVES,"admission_limit":4,
            "per_user_limit":1,"scenarios":[],"faults":[]}
    app.dependency_overrides[get_current_user_id]=fake_auth
    try:
        with patch.object(query,"ai_admission",gate), patch.object(query,"require_course_owner",fake_owner), \
             patch.object(query,"query_cache",QueryEmbeddingCache(128,600)),patch.object(query,"create_embedding",fake_embed), \
             patch.object(query,"retrieve_hybrid_chunks",side_effect=fake_retrieve), \
             patch.object(query,"retrieve_reranked_chunks",side_effect=fake_retrieve), \
             patch.object(gemini_service.httpx,"post",side_effect=fake_post):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://fixture") as client:
                for users in USERS:
                    rows=[];provider["peak"]=0;calls=provider["calls"]
                    start=perf_counter()
                    for wave in range(WAVES):
                        # Separate mock quota from admission capacity; production defaults untouched.
                        with patch.object(gemini_service,"budget",gemini_service.RequestBudget()):
                            rows.extend(await asyncio.gather(*(ask(client,f"fixture-{i}") for i in range(users))))
                    summary=summarize(rows,perf_counter()-start)
                    summary.update(users=users,peak_provider_concurrency=provider["peak"],
                                   provider_calls=provider["calls"]-calls)
                    assert summary["unexpected"]==0 and summary["success"]>0
                    assert summary["provider_calls"]==summary["success"]
                    assert summary["peak_provider_concurrency"]<=4
                    assert all(r["request_id"] for r in rows)
                    assert all(r["retry_after"]=="5" for r in rows if r["status"]==429)
                    assert gate.active==0 and not gate.users
                    if users==1:
                        assert summary["success"]==WAVES
                    report["scenarios"].append(summary)
                    print("Load",json.dumps(summary),flush=True)
                # Same-user burst exercises per-user admission independently of total capacity.
                with patch.object(gemini_service,"budget",gemini_service.RequestBudget()):
                    provider["peak"]=0
                    rows=await asyncio.gather(*(ask(client,"fixture-same") for _ in range(10)))
                assert all(r["status"] in (200,429) for r in rows) and provider["peak"]==1
                report["same_user_burst"]={"success":sum(r["status"]==200 for r in rows),
                    "rejected":sum(r["status"]==429 for r in rows),"peak_provider_concurrency":provider["peak"]}
                for fault,expected,expected_calls in (("database",503,0),("network",503,1),("quota",429,1),("invalid",502,1),("empty",200,0)):
                    with patch.object(gemini_service,"budget",gemini_service.RequestBudget()):
                        provider["fault"]=fault;before=provider["calls"]
                        row=await ask(client,"fixture-fault")
                        assert row["status"]==expected and provider["calls"]-before==expected_calls
                        assert "fixture private error" not in json.dumps(row["body"])
                        if fault=="empty":
                            assert row["body"]["sources"]==[] and "could not find" in row["body"]["answer"].lower()
                        if fault=="quota":
                            # Provider cooldown prevents another upstream call.
                            second=await ask(client,"fixture-fault")
                            assert second["status"]==429 and provider["calls"]-before==1
                        assert gate.active==0 and not gate.users
                        provider["fault"]=None
                    with patch.object(gemini_service,"budget",gemini_service.RequestBudget()):
                        recovery=await ask(client,"fixture-recovery")
                    assert recovery["status"]==200
                    report["faults"].append({"fault":fault,"status":expected,"provider_calls":expected_calls,"recovery_status":200})
                    print("Fault",fault,"passed",flush=True)
    finally:
        limiter.total_tokens=old_tokens
        app.dependency_overrides.pop(get_current_user_id,None)
    return report


if __name__=="__main__":
    report=asyncio.run(run())
    Path("load-report.json").write_text(json.dumps(report,indent=2)+"\n")
    print("Phase 7B load and failure gates passed.")
