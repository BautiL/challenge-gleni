"""Tavily-backed discovery of public social accounts publishing adoptions."""

from __future__ import annotations

import re
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx

from app.domain import (
    SocialAdoptionAccount,
    SocialPlatform,
    SocialSearchProviderError,
    Species,
)
from app.infrastructure.http_retry import request_with_rate_limit_retry

_SEARCH_URL = "https://api.tavily.com/search"
_SOCIAL_DOMAINS = ["instagram.com", "facebook.com", "tiktok.com"]
_NON_PROFILE_PATHS = {
    "about",
    "accounts",
    "challenge",
    "direct",
    "explore",
    "groups",
    "p",
    "permalink.php",
    "photo",
    "posts",
    "profile.php",
    "privacy",
    "reel",
    "reels",
    "stories",
    "tv",
    "videos",
    "watch",
}
_USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9._]+$")
_PAGE_SLUG_PATTERN = re.compile(r"^[A-Za-z0-9._-]+$")
_SPECIES_QUERY = {
    Species.DOG: "perros",
    Species.CAT: "gatos",
    Species.RABBIT: "conejos",
    Species.BIRD: "aves",
    Species.OTHER: "otros animales",
}


class TavilySocialAccountSearchAdapter:
    """``SocialAccountSearchPort`` implementation backed by Tavily Search."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 10.0,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries
        self._client = client

    async def search_accounts(
        self, zone: str, species: Species | None, limit: int
    ) -> list[SocialAdoptionAccount]:
        """Return profile URLs from public search results, excluding post URLs."""
        if not self._api_key:
            raise SocialSearchProviderError("TAVILY_API_KEY is not configured.")
        if not zone.strip():
            raise ValueError("zone must not be empty")
        if limit <= 0:
            return []

        payload: dict[str, Any] = {
            "query": self._build_query(zone, species),
            "search_depth": "basic",
            "topic": "general",
            "max_results": min(limit * 3, 20),
            "include_answer": False,
            "include_raw_content": False,
            "include_domains": _SOCIAL_DOMAINS,
            "include_domains_mode": "restrict",
            "country": "argentina",
            "language": "es",
        }
        data = self._decode(await self._post(payload))
        raw_results = data.get("results")
        if not isinstance(raw_results, list):
            raise SocialSearchProviderError(
                "Tavily returned an unexpected search-results payload."
            )

        accounts: list[SocialAdoptionAccount] = []
        seen_urls: set[str] = set()
        for result in raw_results:
            account = self._to_account(result, zone)
            if account is None or account.profile_url in seen_urls:
                continue
            seen_urls.add(account.profile_url)
            accounts.append(account)
            if len(accounts) == limit:
                break
        return accounts

    @staticmethod
    def _build_query(zone: str, species: Species | None) -> str:
        animal = f"{_SPECIES_QUERY[species]} " if species is not None else "mascotas "
        return (
            f"cuentas de redes sociales con {animal}en adopción en {zone}, "
            "Argentina"
        )

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        try:
            if self._client is not None:
                return await request_with_rate_limit_retry(
                    lambda: self._client.post(
                        _SEARCH_URL, json=payload, headers=headers
                    ),
                    max_retries=self._max_retries,
                )
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                return await request_with_rate_limit_retry(
                    lambda: client.post(
                        _SEARCH_URL, json=payload, headers=headers
                    ),
                    max_retries=self._max_retries,
                )
        except httpx.HTTPError as exc:
            raise SocialSearchProviderError(
                f"Tavily search request failed: {exc}"
            ) from exc

    @staticmethod
    def _decode(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            detail = response.text[:500] if response.text else "no response body"
            if response.status_code == 429:
                raise SocialSearchProviderError(
                    "Tavily rate limit exceeded after retries."
                )
            raise SocialSearchProviderError(
                f"Tavily returned HTTP {response.status_code}: {detail}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise SocialSearchProviderError(
                "Tavily returned a non-JSON response."
            ) from exc
        if not isinstance(data, dict):
            raise SocialSearchProviderError(
                "Tavily returned an unexpected payload."
            )
        return data

    @classmethod
    def _to_account(
        cls, result: Any, zone: str
    ) -> SocialAdoptionAccount | None:
        if not isinstance(result, dict):
            return None
        parsed_profile = cls._profile_url(result.get("url"))
        if parsed_profile is None:
            return None
        platform, handle, profile_url = parsed_profile
        title = result.get("title")
        display_name = (
            title.strip()
            if isinstance(title, str) and title.strip()
            else handle
        )
        return SocialAdoptionAccount(
            platform=platform,
            handle=handle,
            display_name=display_name,
            profile_url=profile_url,
            zone=zone,
            species_focus=[],
            is_verified=False,
        )

    @staticmethod
    def _profile_url(
        raw_url: Any,
    ) -> tuple[SocialPlatform, str, str] | None:
        if not isinstance(raw_url, str):
            return None
        try:
            parts = urlsplit(raw_url.strip())
        except ValueError:
            return None
        host = (parts.hostname or "").lower()
        if host.startswith("www."):
            host = host[4:]
        if parts.scheme != "https" or host not in _SOCIAL_DOMAINS:
            return None

        path_segments = [segment for segment in parts.path.split("/") if segment]
        if host == "tiktok.com":
            if len(path_segments) != 1 or not path_segments[0].startswith("@"):
                return None
            platform = SocialPlatform.TIKTOK
            handle = path_segments[0]
        else:
            if len(path_segments) != 1 or path_segments[0].lower() in _NON_PROFILE_PATHS:
                return None
            platform = (
                SocialPlatform.INSTAGRAM
                if host == "instagram.com"
                else SocialPlatform.FACEBOOK
            )
            handle = f"@{path_segments[0]}"
        pattern = (
            _PAGE_SLUG_PATTERN
            if platform is SocialPlatform.FACEBOOK
            else _USERNAME_PATTERN
        )
        if not pattern.fullmatch(path_segments[0].lstrip("@")):
            return None

        profile_url = urlunsplit(("https", host, f"/{path_segments[0]}", "", ""))
        return platform, handle, profile_url
