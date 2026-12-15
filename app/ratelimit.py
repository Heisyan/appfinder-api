"""Per-IP sliding-window rate limiter kept in process memory (single instance MVP)."""

from __future__ import annotations

import math
import time
from collections import deque
from threading import Lock


class RateLimiter:
    def __init__(self, limit: int, window_s: float = 60.0):
        self.limit = limit
        self.window = window_s
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()
        self._last_sweep = time.monotonic()

    def check(self, key: str) -> int:
        """Record a hit. Returns 0 if allowed, else seconds to wait (Retry-After)."""
        if self.limit <= 0:
            return 0
        now = time.monotonic()
        with self._lock:
            if now - self._last_sweep > self.window:
                self._sweep(now)
            hits = self._hits.setdefault(key, deque())
            while hits and now - hits[0] >= self.window:
                hits.popleft()
            if len(hits) >= self.limit:
                return max(1, math.ceil(self.window - (now - hits[0])))
            hits.append(now)
            return 0

    def _sweep(self, now: float) -> None:
        for key in [k for k, h in self._hits.items() if not h or now - h[-1] >= self.window]:
            del self._hits[key]
        self._last_sweep = now
