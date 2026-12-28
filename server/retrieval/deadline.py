"""Running slow network calls side by side with one overall time budget."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import TypeVar

T = TypeVar("T")
# Separate from asyncio's default pool, so that calls still running after their
# deadline cannot hold up other work. Each one has its own timeout and ends soon.
_pool = ThreadPoolExecutor(max_workers=32, thread_name_prefix="network")


async def gather_within(seconds: float, calls: Sequence[Callable[[], T]]) -> list[T | None]:
    """Results in order, with None for any call that failed or missed the deadline.

    A late call keeps running in the background, so calls must return their
    result instead of modifying anything shared.
    """
    if not calls:
        return []
    loop = asyncio.get_running_loop()
    futures = [loop.run_in_executor(_pool, call) for call in calls]
    done, late = await asyncio.wait(futures, timeout=seconds)
    for future in late:
        future.cancel()
    return [future.result() if future in done and not future.exception() else None for future in futures]
