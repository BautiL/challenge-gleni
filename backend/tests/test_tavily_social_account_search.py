"""Unit tests for public social-account discovery through Tavily."""

from __future__ import annotations

import unittest
from typing import Any

import httpx

from app.domain import SocialPlatform, Species
from app.domain.exceptions import SocialSearchProviderError
from app.infrastructure.search import TavilySocialAccountSearchAdapter


class _FakeClient:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def post(
        self, url: str, *, json: dict[str, Any], headers: dict[str, str]
    ) -> httpx.Response:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.response


class TavilySocialAccountSearchAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_maps_only_public_profile_results(self) -> None:
        client = _FakeClient(
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Rescate Patitas",
                            "url": "https://www.instagram.com/rescate_patitas/?hl=es",
                        },
                        {
                            "title": "Instagram post",
                            "url": "https://www.instagram.com/p/abc123/",
                        },
                        {
                            "title": "TikTok adopciones",
                            "url": "https://www.tiktok.com/@adopciones",
                        },
                    ]
                },
            )
        )
        adapter = TavilySocialAccountSearchAdapter(
            api_key="test-key", client=client  # type: ignore[arg-type]
        )

        accounts = await adapter.search_accounts("CABA", Species.DOG, 5)

        self.assertEqual([account.platform for account in accounts], [
            SocialPlatform.INSTAGRAM,
            SocialPlatform.TIKTOK,
        ])
        self.assertEqual(accounts[0].profile_url, "https://instagram.com/rescate_patitas")
        self.assertEqual(accounts[0].handle, "@rescate_patitas")
        self.assertFalse(accounts[0].is_verified)
        self.assertEqual(accounts[0].species_focus, [])

        sent = client.calls[0]
        self.assertEqual(sent["url"], "https://api.tavily.com/search")
        self.assertEqual(sent["headers"]["Authorization"], "Bearer test-key")
        self.assertEqual(sent["json"]["country"], "argentina")
        self.assertIn("perros", sent["json"]["query"])
        self.assertEqual(sent["json"]["include_domains_mode"], "restrict")

    async def test_raises_provider_error_on_failed_response(self) -> None:
        adapter = TavilySocialAccountSearchAdapter(
            api_key="test-key",
            client=_FakeClient(httpx.Response(403, text="forbidden")),  # type: ignore[arg-type]
        )

        with self.assertRaisesRegex(SocialSearchProviderError, "HTTP 403"):
            await adapter.search_accounts("CABA", None, 5)

    async def test_raises_provider_error_on_malformed_response(self) -> None:
        adapter = TavilySocialAccountSearchAdapter(
            api_key="test-key",
            client=_FakeClient(httpx.Response(200, json={})),  # type: ignore[arg-type]
        )

        with self.assertRaisesRegex(SocialSearchProviderError, "unexpected"):
            await adapter.search_accounts("CABA", None, 5)

    async def test_returns_empty_without_request_for_zero_limit(self) -> None:
        client = _FakeClient(httpx.Response(200, json={"results": []}))
        adapter = TavilySocialAccountSearchAdapter(
            api_key="test-key", client=client  # type: ignore[arg-type]
        )

        self.assertEqual(await adapter.search_accounts("CABA", None, 0), [])
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
