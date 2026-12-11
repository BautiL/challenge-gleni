"""Tavily-backed discovery of public pet-care guidance."""

from __future__ import annotations

import hashlib
from typing import Any

import httpx

from app.domain import CareGuideline, PetCareSearchProviderError, Species
from app.infrastructure.http_retry import request_with_rate_limit_retry

_SEARCH_URL = "https://api.tavily.com/search"
_SPECIES_QUERY = {
    Species.DOG: "perros",
    Species.CAT: "gatos",
    Species.RABBIT: "conejos",
    Species.BIRD: "aves",
    Species.OTHER: "otras mascotas",
}


class TavilyPetCareSearchAdapter:
    """Find sourced pet-care guidance through Tavily Search."""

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

    async def search_guidelines(
        self, query: str, species: Species | None, limit: int
    ) -> list[CareGuideline]:
        if not self._api_key:
            raise PetCareSearchProviderError("TAVILY_API_KEY is not configured.")
        if not query.strip():
            raise ValueError("query must not be empty")
        if limit <= 0:
            return []

        payload: dict[str, Any] = {
            "query": f"{query} guía de cuidado veterinaria confiable",
            "search_depth": "basic",
            "topic": "general",
            "max_results": min(limit * 3, 20),
            "include_answer": False,
            "include_raw_content": False,
            "country": "argentina",
            "language": "es",
        }
        data = self._decode(await self._post(payload))
        raw_results = data.get("results")
        if not isinstance(raw_results, list):
            raise PetCareSearchProviderError(
                "Tavily returned an unexpected search-results payload."
            )

        guidelines: list[CareGuideline] = []
        seen_urls: set[str] = set()
        for result in raw_results:
            guideline = self._to_guideline(result, species)
            if guideline is None or guideline.source in seen_urls:
                continue
            seen_urls.add(guideline.source)
            guidelines.append(guideline)
            if len(guidelines) == limit:
                break
        return guidelines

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
            raise PetCareSearchProviderError(
                f"Tavily search request failed: {exc}"
            ) from exc

    @staticmethod
    def _decode(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            detail = response.text[:500] if response.text else "no response body"
            if response.status_code == 429:
                raise PetCareSearchProviderError(
                    "Tavily rate limit exceeded after retries."
                )
            raise PetCareSearchProviderError(
                f"Tavily returned HTTP {response.status_code}: {detail}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise PetCareSearchProviderError(
                "Tavily returned a non-JSON response."
            ) from exc
        if not isinstance(data, dict):
            raise PetCareSearchProviderError(
                "Tavily returned an unexpected payload."
            )
        return data

    @staticmethod
    def _to_guideline(
        result: Any, species: Species | None
    ) -> CareGuideline | None:
        if not isinstance(result, dict):
            return None
        url = result.get("url")
        content = result.get("content")
        title = result.get("title")
        if (
            not isinstance(url, str)
            or not url.startswith("https://")
            or not isinstance(content, str)
            or not content.strip()
        ):
            return None

        source = url.strip()
        topic = (
            title.strip()
            if isinstance(title, str) and title.strip()
            else f"Guía de cuidado para {_SPECIES_QUERY.get(species, 'mascotas')}"
        )
        identifier = hashlib.sha256(source.encode("utf-8")).hexdigest()[:32]
        return CareGuideline(
            id=f"web-{identifier}",
            species=species or Species.OTHER,
            topic=topic,
            content=content.strip(),
            source=source,
        )
