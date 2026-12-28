"""Per-provider throttling and failure isolation."""
from __future__ import annotations

import asyncio
import time
from typing import Any


class RateLimiter:
    """Caps in-flight requests and enforces a minimum gap between request starts.

    Some providers (Groq, in practice) answer bursts by resetting the TCP
    connection rather than returning 429, so requests are spaced up front.
    """

    def __init__(self, max_concurrent: int = 2, min_interval: float = 0.4) -> None:
        self._semaphore = asyncio.Semaphore(max(1, max_concurrent))
        self._lock = asyncio.Lock()
        self._min_interval = max(0.0, min_interval)
        self._last_call = float("-inf")

    async def __aenter__(self) -> "RateLimiter":
        await self._semaphore.acquire()
        try:
            async with self._lock:
                wait = self._last_call + self._min_interval - time.monotonic()
                if wait > 0:
                    await asyncio.sleep(wait)
                self._last_call = time.monotonic()
        except BaseException:
            self._semaphore.release()
            raise
        return self

    async def __aexit__(self, *exc: Any) -> None:
        self._semaphore.release()
