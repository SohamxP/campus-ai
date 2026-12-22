"""Gemini SSE transport. Same approved model and budget; no retries or fallback."""
import json
from time import monotonic
import httpx
from fastapi import HTTPException
from app.services import gemini_service as gemini
from app.core_config import settings
from app.observability import count_event

MAX_ANSWER=16000


async def sse_payloads(lines):
    """Parse complete SSE data events; ignore comments and non-data fields."""
    data=[]
    size=0
    async for line in lines:
        if not line:
            if data:
                yield json.loads("\n".join(data))
                data=[];size=0
        elif line.startswith("data:"):
            value=line[5:].lstrip(" ")
            size+=len(value)
            if size>262144:
                raise ValueError("SSE event too large")
            data.append(value)
    if data:
        # Do not accept a truncated final SSE frame.
        raise ValueError("Incomplete SSE frame")


async def stream_generate(prompt,user_id):
    if not settings.gemini_api_key or not settings.gemini_free_tier_confirmed or settings.gemini_model!=gemini.FREE_MODEL:
        raise HTTPException(503,"AI is not configured for approved free-tier use.")
    if len(prompt)>24000:
        raise HTTPException(400,"AI request exceeds the configured size limit.")
    gemini.budget.reserve(user_id)
    deadline=monotonic()+90
    total=0
    stopped=False
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(45.0,connect=8.0),follow_redirects=False) as client:
            async with client.stream("POST",f"https://generativelanguage.googleapis.com/v1beta/models/{gemini.FREE_MODEL}:streamGenerateContent",
                params={"alt":"sse"},headers={"x-goog-api-key":settings.gemini_api_key,"Content-Type":"application/json"},
                json={"contents":[{"role":"user","parts":[{"text":prompt}]}],
                      "generationConfig":{"maxOutputTokens":1500,"temperature":0.2,"thinkingConfig":{"thinkingLevel":"MINIMAL"}}}) as response:
                if response.status_code==429:
                    gemini.budget.pause();count_event("quota_rejected")
                    raise HTTPException(429,"Gemini quota exhausted. Try again later.")
                if not response.is_success:
                    raise HTTPException(503,"AI provider is temporarily unavailable.")
                async for payload in sse_payloads(response.aiter_lines()):
                    if monotonic()>deadline:
                        raise HTTPException(503,"AI response took too long.")
                    if payload.get("error") or payload.get("promptFeedback",{}).get("blockReason"):
                        raise ValueError("Blocked stream")
                    candidates=payload.get("candidates",[])
                    if not candidates:
                        continue
                    candidate=candidates[0]
                    reason=candidate.get("finishReason")
                    if reason and reason!="STOP":
                        raise ValueError("Incomplete stream")
                    text="".join(p.get("text","") for p in candidate.get("content",{}).get("parts",[]) if not p.get("thought"))
                    if text:
                        total+=len(text)
                        if total>MAX_ANSWER:
                            raise ValueError("Answer too long")
                        yield text
                    if reason=="STOP":
                        stopped=True
                        break
        if not stopped or not total:
            raise ValueError("Missing completion")
    except httpx.RequestError:
        raise HTTPException(503,"AI connection interrupted. Try again later.") from None
    except (ValueError,TypeError,KeyError,IndexError,AttributeError):
        raise HTTPException(502,"AI returned an incomplete response. Nothing was saved.") from None
