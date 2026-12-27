"""Throttling primitives shared by government transaction collectors.

RateLimiter -- async rate limiter with sliding-window RPM cap and jittered inter-request delays.
ConcurrencyLimiter -- caps the number of concurrent collector tasks.
"""

from __future__ import annotations

import asyncio
import random
import time
from types import TracebackType

from main.config.logging import get_logger

logger = get_logger(__name__, component="base_collector")


# ---------------------------------------------------------------------------
# RateLimiter
# ---------------------------------------------------------------------------


class RateLimiter:
    """Async rate limiter with sliding-window RPM cap and jittered delays.

    Ensures no more than *rpm* requests are issued within any 60-second
    rolling window.  Additionally inserts a small random delay between
    consecutive requests to avoid bursty traffic patterns against upstream APIs.

    Args:
        rpm: Maximum requests per minute.
        min_delay: Minimum delay in seconds between consecutive requests.
        max_delay: Maximum delay in seconds between consecutive requests.
            When both are 0.0, no inter-request jitter is applied.
    """

    def __init__(
        self,
        rpm: int,
        min_delay: float = 0.5,
        max_delay: float = 2.0,
    ) -> None:
        if rpm <= 0:
            raise ValueError("rpm must be a positive integer")
        if min_delay < 0 or max_delay < 0:
            raise ValueError("delay values must be non-negative")
        if max_delay < min_delay:
            raise ValueError("max_delay must be >= min_delay")
        self._rpm = rpm
        self._min_delay = min_delay
        self._max_delay = max_delay
        self._window: float = 60.0  # seconds
        self._timestamps: list[float] = []
        self._lock = asyncio.Lock()

    async def acquire(self) -> None:
        """Wait if necessary to stay under the configured rate limit.

        Applies two controls:
        1. Sliding-window RPM cap -- blocks if the window is full.
        2. Jittered inter-request delay -- adds a random sleep between
           min_delay and max_delay before allowing the request through.
        """
        async with self._lock:
            now = time.monotonic()
            # Prune timestamps outside the current window
            cutoff = now - self._window
            self._timestamps = [t for t in self._timestamps if t > cutoff]

            if len(self._timestamps) >= self._rpm:
                # Must wait until the oldest timestamp exits the window
                sleep_until = self._timestamps[0] + self._window
                delay = sleep_until - now
                if delay > 0:
                    logger.debug("rate_limiter_sleeping", delay_seconds=delay)
                    await asyncio.sleep(delay)

                # Re-prune after sleeping
                now = time.monotonic()
                cutoff = now - self._window
                self._timestamps = [t for t in self._timestamps if t > cutoff]

            # Apply jittered inter-request delay
            if self._max_delay > 0:
                jitter = random.uniform(self._min_delay, self._max_delay)
                if jitter > 0:
                    logger.debug("Rate limiter jitter delay %.2fs", jitter)
                    await asyncio.sleep(jitter)

            self._timestamps.append(time.monotonic())


# ---------------------------------------------------------------------------
# ConcurrencyLimiter
# ---------------------------------------------------------------------------


class ConcurrencyLimiter:
    """Limits the number of concurrently executing collector tasks.

    Wraps an asyncio.Semaphore to cap how many upstream fetches run at
    the same time, preventing resource exhaustion and abusive parallelism.

    Args:
        max_concurrent: Maximum number of concurrent tasks.
    """

    def __init__(self, max_concurrent: int = 3) -> None:
        if max_concurrent <= 0:
            raise ValueError("max_concurrent must be a positive integer")
        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._max_concurrent = max_concurrent

    @property
    def max_concurrent(self) -> int:
        """Return the configured concurrency limit."""
        return self._max_concurrent

    async def __aenter__(self) -> ConcurrencyLimiter:
        await self._semaphore.acquire()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        self._semaphore.release()
