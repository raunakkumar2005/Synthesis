"""Request limits protecting model quotas and passwords."""
from __future__ import annotations

import time
from collections import deque


class SlidingLimit:
    """Allows `limit` events per key in any window of `seconds`, held in memory."""

    def __init__(self, limit: int, seconds: float = 3600.0) -> None:
        self._limit = limit
        self._seconds = seconds
        self._hits: dict[str, deque[float]] = {}

    def allow(self, key: str) -> bool:
        cutoff = time.monotonic() - self._seconds
        for old in [k for k, hits in self._hits.items() if hits[-1] <= cutoff]:
            del self._hits[old]
        hits = self._hits.get(key, deque())
        while hits and hits[0] <= cutoff:
            hits.popleft()
        if len(hits) >= self._limit:
            return False
        hits.append(time.monotonic())
        self._hits[key] = hits
        return True
