"""One bounded Gemini request; no paid-provider fallback or automatic retry."""
import logging
import threading
import time
from collections import deque
from typing import Any

import httpx
from fastapi import HTTPException

from app.core_config import settings
from app.observability import count_event

logger = logging.getLogger(__name__)
FREE_MODEL = "gemini-3.5-flash-lite"


class RequestBudget:
    """Process-local rolling limits. Google project billing must remain disabled."""
    def __init__(self):
        self._lock = threading.Lock()
        self._events = deque()
        self._blocked_until = 0.0

    def reserve(self, user_id: str):
        now = time.monotonic()
        with self._lock:
            while self._events and self._events[0][0] <= now - 86400:
                self._events.popleft()
            if (now < self._blocked_until
                or len(self._events) >= settings.gemini_requests_per_day
                or sum(t > now - 60 for t, _ in self._events) >= settings.gemini_requests_per_minute
                or sum(u == user_id for _, u in self._events) >= settings.gemini_user_requests_per_day):
                count_event("quota_rejected")
                raise HTTPException(429, "AI usage limit reached. Try again later; saved study materials remain available.")
            self._events.append((now, user_id))

    def pause(self):
        with self._lock:
            self._blocked_until = max(self._blocked_until, time.monotonic() + 60)


budget = RequestBudget()


def generate(prompt: str, user_id: str, *, schema: dict[str, Any] | None = None, max_output_tokens: int = 1200) -> str:
    if not settings.gemini_api_key or not settings.gemini_free_tier_confirmed:
        raise HTTPException(503, "AI is not configured for free-tier use yet.")
    if settings.gemini_model != FREE_MODEL:
        raise HTTPException(503, "Only the approved Gemini Flash-Lite model is enabled.")
    if len(prompt) > 24000 or not 1 <= max_output_tokens <= 4096:
        raise HTTPException(400, "AI request exceeds the configured size limit.")
    budget.reserve(user_id)
    config: dict[str, Any] = {"maxOutputTokens": max_output_tokens, "temperature": 0.2, "thinkingConfig": {"thinkingLevel": "MINIMAL"}}
    if schema is not None:
        config.update(responseMimeType="application/json", responseJsonSchema=schema)
    try:
        response = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{FREE_MODEL}:generateContent",
            headers={"x-goog-api-key": settings.gemini_api_key, "Content-Type": "application/json"},
            json={"contents": [{"role": "user", "parts": [{"text": prompt}]}], "generationConfig": config},
            timeout=httpx.Timeout(45.0, connect=8.0),
            follow_redirects=False,
        )
    except httpx.RequestError:
        logger.warning("Gemini network request failed")
        raise HTTPException(503, "AI is temporarily unavailable. Try again later.") from None
    if response.status_code == 429:
        budget.pause()
        count_event("quota_rejected")
        raise HTTPException(429, "Gemini quota exhausted or rate limited. Try again later; no paid fallback is used.")
    if not response.is_success:
        logger.warning("Gemini request failed: HTTP %d", response.status_code)
        raise HTTPException(503, "AI provider is unavailable or its configuration needs attention.")
    try:
        candidate = response.json()["candidates"][0]
        if candidate.get("finishReason") != "STOP":
            raise ValueError("Incomplete or blocked response")
        result = "".join(p.get("text", "") for p in candidate["content"]["parts"] if not p.get("thought")).strip()
        if not result:
            raise ValueError("Empty response")
        return result
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise HTTPException(502, "AI returned an incomplete or unusable response. Please try again.") from None
