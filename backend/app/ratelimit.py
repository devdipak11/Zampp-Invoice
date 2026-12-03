"""In-memory sliding-window rate limit for uploads (per client IP)."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

from .config import get_settings


class SlidingWindow:
    def __init__(self, window_seconds: int = 3600):
        self.window = window_seconds
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int | None = None) -> bool:
        limit = limit if limit is not None else get_settings().uploads_per_hour
        now = time.monotonic()
        with self.lock:
            dq = self.hits[key]
            while dq and now - dq[0] > self.window:
                dq.popleft()
            if len(dq) >= limit:
                return False
            dq.append(now)
            return True

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


upload_limiter = SlidingWindow()
