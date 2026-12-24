"""
Simple in-memory sliding-window rate limiter (requirement #13).

Deliberately dependency-free (no Redis) since JARVIS is a single-process
personal assistant bound to localhost by default; swap for a shared store
only if you cluster the API across processes.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, limit_per_minute: int):
        self.limit = limit_per_minute
        self._hits: dict[str, deque] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.time()
        window = self._hits[key]
        while window and now - window[0] > 60:
            window.popleft()
        if len(window) >= self.limit:
            return False
        window.append(now)
        return True
