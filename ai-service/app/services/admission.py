"""Fail-fast, process-local capacity control for authenticated AI requests."""
from collections import defaultdict
from contextlib import contextmanager
from threading import Lock

from fastapi import HTTPException
from app.core_config import settings
from app.observability import count_event


class Admission:
    def __init__(self,maximum,per_user):
        self.maximum=maximum
        self.per_user=per_user
        self.active=0
        self.users=defaultdict(int)
        self.lock=Lock()

    @contextmanager
    def acquire(self,user_id):
        with self.lock:
            if self.active>=self.maximum or self.users.get(user_id,0)>=self.per_user:
                count_event("admission_rejected")
                raise HTTPException(429,"AI is busy. Try again shortly.",headers={"Retry-After":"5"})
            self.active+=1
            self.users[user_id]+=1
        try:
            yield
        finally:
            with self.lock:
                self.active-=1
                self.users[user_id]-=1
                if not self.users[user_id]:
                    del self.users[user_id]


ai_admission=Admission(settings.ai_max_concurrent,settings.ai_max_concurrent_per_user)
