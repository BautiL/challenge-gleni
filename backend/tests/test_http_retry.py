"""Tests for the shared external API rate-limit policy."""

from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app.infrastructure.http_retry import request_with_rate_limit_retry


class HttpRetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_retries_429_and_honors_retry_after(self) -> None:
        responses = iter(
            [
                httpx.Response(429, headers={"Retry-After": "3"}),
                httpx.Response(200, json={"ok": True}),
            ]
        )
        calls = 0

        async def request() -> httpx.Response:
            nonlocal calls
            calls += 1
            return next(responses)

        with patch(
            "app.infrastructure.http_retry.asyncio.sleep",
            new_callable=AsyncMock,
        ) as sleep:
            response = await request_with_rate_limit_retry(request)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(calls, 2)
        sleep.assert_awaited_once_with(3.0)

    async def test_uses_bounded_exponential_backoff_without_retry_after(self) -> None:
        responses = iter(
            [
                httpx.Response(429),
                httpx.Response(429),
                httpx.Response(200),
            ]
        )

        async def request() -> httpx.Response:
            return next(responses)

        with patch(
            "app.infrastructure.http_retry.asyncio.sleep",
            new_callable=AsyncMock,
        ) as sleep:
            response = await request_with_rate_limit_retry(
                request,
                base_delay_seconds=2,
                max_delay_seconds=3,
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(sleep.await_args_list[0].args, (2.0,))
        self.assertEqual(sleep.await_args_list[1].args, (3.0,))

    async def test_returns_last_429_after_retries_are_exhausted(self) -> None:
        calls = 0

        async def request() -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(429)

        with patch(
            "app.infrastructure.http_retry.asyncio.sleep",
            new_callable=AsyncMock,
        ):
            response = await request_with_rate_limit_retry(request, max_retries=2)

        self.assertEqual(response.status_code, 429)
        self.assertEqual(calls, 3)

    async def test_does_not_retry_other_http_statuses(self) -> None:
        calls = 0

        async def request() -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(503)

        with patch(
            "app.infrastructure.http_retry.asyncio.sleep",
            new_callable=AsyncMock,
        ) as sleep:
            response = await request_with_rate_limit_retry(request)

        self.assertEqual(response.status_code, 503)
        self.assertEqual(calls, 1)
        sleep.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
