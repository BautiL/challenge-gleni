"""Shared retry policy for external HTTP APIs."""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx

DEFAULT_MAX_RETRIES = 2
DEFAULT_BASE_DELAY_SECONDS = 1.0
DEFAULT_MAX_DELAY_SECONDS = 30.0


async def request_with_rate_limit_retry(
    request: Callable[[], Awaitable[httpx.Response]],
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
    base_delay_seconds: float = DEFAULT_BASE_DELAY_SECONDS,
    max_delay_seconds: float = DEFAULT_MAX_DELAY_SECONDS,
) -> httpx.Response:
    """Retry HTTP 429 responses using Retry-After or bounded exponential backoff."""
    if max_retries < 0:
        raise ValueError("max_retries cannot be negative")
    if base_delay_seconds <= 0:
        raise ValueError("base_delay_seconds must be positive")
    if max_delay_seconds <= 0:
        raise ValueError("max_delay_seconds must be positive")

    for attempt in range(max_retries + 1):
        response = await request()
        if response.status_code != 429 or attempt == max_retries:
            return response

        delay = _retry_delay(
            response,
            attempt=attempt,
            base_delay_seconds=base_delay_seconds,
            max_delay_seconds=max_delay_seconds,
        )
        await asyncio.sleep(delay)

    raise AssertionError("unreachable")


def _retry_delay(
    response: httpx.Response,
    *,
    attempt: int,
    base_delay_seconds: float,
    max_delay_seconds: float,
) -> float:
    retry_after = response.headers.get("Retry-After")
    if retry_after:
        try:
            seconds = float(retry_after)
            if seconds >= 0:
                return min(seconds, max_delay_seconds)
        except ValueError:
            try:
                retry_at = parsedate_to_datetime(retry_after)
                if retry_at.tzinfo is None:
                    retry_at = retry_at.replace(tzinfo=timezone.utc)
                seconds = (retry_at - datetime.now(timezone.utc)).total_seconds()
                if seconds >= 0:
                    return min(seconds, max_delay_seconds)
            except (TypeError, ValueError, OverflowError):
                pass

    return min(base_delay_seconds * (2**attempt), max_delay_seconds)
