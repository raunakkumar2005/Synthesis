"""Leaving a broken service alone for a while."""
from __future__ import annotations

import time


class CircuitBreaker:
    """Skips a service for a cooldown window after consecutive failures, so a
    broken service does not cost its full retry budget on every call."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 45.0) -> None:
        self.failure_threshold = max(1, failure_threshold)
        self.cooldown_seconds = max(0.0, cooldown_seconds)
        self._failures = 0
        self._open_until = float("-inf")

    @property
    def is_open(self) -> bool:
        return time.monotonic() < self._open_until

    def record_success(self) -> None:
        self._failures = 0
        self._open_until = float("-inf")

    def record_failure(self) -> None:
        self._failures += 1
        if self._failures >= self.failure_threshold:
            self._open_until = time.monotonic() + self.cooldown_seconds
