"""Tests for the collector base throttling primitives: RateLimiter and ConcurrencyLimiter."""

from __future__ import annotations

import time

import pytest

from main.collectors.base import ConcurrencyLimiter, RateLimiter


class TestRateLimiter:
    async def test_acquire_does_not_block_under_limit(self) -> None:
        limiter = RateLimiter(rpm=60, min_delay=0.0, max_delay=0.0)
        start = time.monotonic()
        await limiter.acquire()
        elapsed = time.monotonic() - start
        assert elapsed < 0.1

    async def test_multiple_acquires_under_limit(self) -> None:
        limiter = RateLimiter(rpm=10, min_delay=0.0, max_delay=0.0)
        start = time.monotonic()
        for _ in range(5):
            await limiter.acquire()
        elapsed = time.monotonic() - start
        assert elapsed < 0.5

    def test_invalid_rpm_raises(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            RateLimiter(rpm=0)
        with pytest.raises(ValueError, match="positive integer"):
            RateLimiter(rpm=-5)


class TestConcurrencyLimiter:
    def test_invalid_limit_raises(self) -> None:
        with pytest.raises(ValueError, match="positive integer"):
            ConcurrencyLimiter(max_concurrent=0)

    async def test_context_manager_acquires_and_releases(self) -> None:
        limiter = ConcurrencyLimiter(max_concurrent=2)
        async with limiter as acquired:
            assert acquired is limiter
            assert limiter.max_concurrent == 2
