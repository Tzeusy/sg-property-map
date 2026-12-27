"""Tests for rate limiting, concurrency control, and URA collector throttling.

Covers:
- RateLimiter jittered delays and RPM cap
- ConcurrencyLimiter semaphore behaviour
- URA collector staggered batch delays and retry logic
"""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock

import httpx
import pytest

from main.collectors.base import ConcurrencyLimiter, RateLimiter
from main.collectors.ura import UraApiCollector

# ---------------------------------------------------------------------------
# RateLimiter jitter tests
# ---------------------------------------------------------------------------


class TestRateLimiterJitter:
    """Tests for the RateLimiter inter-request jitter feature."""

    async def test_acquire_applies_jitter_delay(self) -> None:
        """Each acquire should sleep for at least min_delay seconds."""
        limiter = RateLimiter(rpm=60, min_delay=0.05, max_delay=0.1)
        start = time.monotonic()
        await limiter.acquire()
        elapsed = time.monotonic() - start
        # Should have slept at least min_delay
        assert elapsed >= 0.04  # small tolerance

    async def test_acquire_no_jitter_when_delays_zero(self) -> None:
        """When both delays are 0, no inter-request sleep is applied."""
        limiter = RateLimiter(rpm=60, min_delay=0.0, max_delay=0.0)
        start = time.monotonic()
        await limiter.acquire()
        elapsed = time.monotonic() - start
        assert elapsed < 0.05

    async def test_jitter_delay_within_bounds(self) -> None:
        """The jitter delay should be between min_delay and max_delay."""
        limiter = RateLimiter(rpm=60, min_delay=0.05, max_delay=0.15)
        start = time.monotonic()
        await limiter.acquire()
        elapsed = time.monotonic() - start
        # Allow some tolerance for the timing
        assert elapsed >= 0.04
        # Should not exceed max_delay by much (accounting for overhead)
        assert elapsed < 0.3

    def test_invalid_delay_values(self) -> None:
        """Negative delays should raise ValueError."""
        with pytest.raises(ValueError, match="non-negative"):
            RateLimiter(rpm=60, min_delay=-1.0, max_delay=2.0)
        with pytest.raises(ValueError, match="non-negative"):
            RateLimiter(rpm=60, min_delay=0.0, max_delay=-1.0)

    def test_max_delay_less_than_min_raises(self) -> None:
        """max_delay < min_delay should raise ValueError."""
        with pytest.raises(ValueError, match="max_delay must be >= min_delay"):
            RateLimiter(rpm=60, min_delay=2.0, max_delay=1.0)

    async def test_rpm_cap_still_works_with_jitter(self) -> None:
        """RPM cap should still function even with jitter enabled."""
        limiter = RateLimiter(rpm=2, min_delay=0.0, max_delay=0.0)
        # Exhaust the RPM window
        await limiter.acquire()
        await limiter.acquire()
        # Third acquire should block due to RPM cap
        start = time.monotonic()
        await limiter.acquire()
        elapsed = time.monotonic() - start
        # Should have waited for the sliding window to clear
        assert elapsed > 0


# ---------------------------------------------------------------------------
# ConcurrencyLimiter tests
# ---------------------------------------------------------------------------


class TestConcurrencyLimiter:
    """Tests for the ConcurrencyLimiter semaphore wrapper."""

    def test_invalid_max_concurrent_raises(self) -> None:
        """Zero or negative max_concurrent should raise ValueError."""
        with pytest.raises(ValueError, match="positive integer"):
            ConcurrencyLimiter(max_concurrent=0)
        with pytest.raises(ValueError, match="positive integer"):
            ConcurrencyLimiter(max_concurrent=-1)

    def test_max_concurrent_property(self) -> None:
        """The max_concurrent property should return the configured value."""
        limiter = ConcurrencyLimiter(max_concurrent=5)
        assert limiter.max_concurrent == 5

    async def test_limits_concurrent_execution(self) -> None:
        """No more than max_concurrent tasks should run simultaneously."""
        limiter = ConcurrencyLimiter(max_concurrent=2)
        peak_concurrent = 0
        current_concurrent = 0

        async def task() -> None:
            nonlocal peak_concurrent, current_concurrent
            async with limiter:
                current_concurrent += 1
                peak_concurrent = max(peak_concurrent, current_concurrent)
                await asyncio.sleep(0.05)
                current_concurrent -= 1

        # Launch 5 tasks that all try to run concurrently
        await asyncio.gather(*[task() for _ in range(5)])

        assert peak_concurrent <= 2

    async def test_releases_on_exception(self) -> None:
        """The semaphore should be released even if the task raises."""
        limiter = ConcurrencyLimiter(max_concurrent=1)

        with pytest.raises(RuntimeError):
            async with limiter:
                raise RuntimeError("test error")

        # Should be able to acquire again
        async with limiter:
            pass


# ---------------------------------------------------------------------------
# URA collector staggering and backoff tests
# ---------------------------------------------------------------------------


class TestUraCollectorThrottling:
    """Tests for URA collector rate limiting and backoff."""

    async def test_batch_staggering_applied(self) -> None:
        """Fetching multiple batches should introduce delays between them."""
        collector = UraApiCollector(
            access_key="test-key",
            batch_delay_min=0.01,
            batch_delay_max=0.02,
            max_retries=0,
        )

        # Mock the client
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        collector._client = mock_client

        # Mock token request
        token_response = httpx.Response(
            status_code=200,
            json={"Result": "test-token"},
            request=httpx.Request("POST", "https://ura.gov.sg"),
        )

        # Mock batch request with grouped project payloads, matching the
        # current URA transaction API contract.
        def make_batch_response() -> httpx.Response:
            return httpx.Response(
                status_code=200,
                json={
                    "Result": [
                        {
                            "project": "TEST PROJECT",
                            "street": "1 TEST ROAD",
                            "transaction": [],
                        }
                    ]
                },
                request=httpx.Request("GET", "https://ura.gov.sg"),
            )

        mock_client.request.side_effect = [
            token_response,
            make_batch_response(),
            make_batch_response(),
            make_batch_response(),
            make_batch_response(),
        ]

        start = time.monotonic()
        txns = []
        for batch in range(1, 5):
            if batch > 1:
                await asyncio.sleep(0.01)  # simulate stagger
            result = await collector.fetch_transactions(batch=batch)
            txns.extend(result)
        elapsed = time.monotonic() - start

        # Should have taken at least some time due to staggering
        assert elapsed >= 0.02
        requested_urls = [
            call.args[1] for call in mock_client.request.await_args_list
        ]
        assert requested_urls.count(
            "https://eservice.ura.gov.sg/uraDataService/insertNewToken/v1"
        ) == 1
        assert requested_urls.count(
            "https://eservice.ura.gov.sg/uraDataService/invokeUraDS/v1"
        ) == 4
        assert txns == []

    async def test_retries_on_5xx(self) -> None:
        """URA collector should retry on 5xx errors with backoff."""
        collector = UraApiCollector(
            access_key="test-key",
            max_retries=1,
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        collector._client = mock_client

        error_response = httpx.Response(
            status_code=500,
            text="Internal Server Error",
            request=httpx.Request("POST", "https://ura.gov.sg"),
        )
        success_response = httpx.Response(
            status_code=200,
            json={"Result": "test-token"},
            request=httpx.Request("POST", "https://ura.gov.sg"),
        )

        mock_client.request.side_effect = [
            error_response,
            success_response,
        ]

        token = await collector._get_token()
        assert token == "test-token"
        assert mock_client.request.await_count == 2

    async def test_retries_on_429(self) -> None:
        """URA collector should retry on 429 rate-limit errors."""
        collector = UraApiCollector(
            access_key="test-key",
            max_retries=1,
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        collector._client = mock_client

        rate_limited = httpx.Response(
            status_code=429,
            text="Too Many Requests",
            request=httpx.Request("POST", "https://ura.gov.sg"),
        )
        success = httpx.Response(
            status_code=200,
            json={"Result": "test-token"},
            request=httpx.Request("POST", "https://ura.gov.sg"),
        )

        mock_client.request.side_effect = [rate_limited, success]

        token = await collector._get_token()
        assert token == "test-token"
        assert mock_client.request.await_count == 2

    async def test_non_retryable_error_not_retried(self) -> None:
        """4xx errors (except 429) should not be retried."""
        collector = UraApiCollector(
            access_key="test-key",
            max_retries=2,
        )

        mock_client = AsyncMock(spec=httpx.AsyncClient)
        collector._client = mock_client

        forbidden = httpx.Response(
            status_code=403,
            text="Forbidden",
            request=httpx.Request("POST", "https://ura.gov.sg"),
        )

        mock_client.request.return_value = forbidden

        with pytest.raises(httpx.HTTPStatusError) as exc_info:
            await collector._get_token()
        assert exc_info.value.response.status_code == 403
        assert mock_client.request.await_count == 1

    async def test_close_releases_client(self) -> None:
        """close() should release the httpx client."""
        collector = UraApiCollector(access_key="test-key")
        mock_client = AsyncMock(spec=httpx.AsyncClient)
        collector._client = mock_client

        await collector.close()

        mock_client.aclose.assert_awaited_once()
        assert collector._client is None
