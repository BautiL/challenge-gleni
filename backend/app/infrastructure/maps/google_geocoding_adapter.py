"""Google Geocoding adapter for resolving coordinates to a place name."""

from __future__ import annotations

from typing import Any

import httpx

from app.domain import GeoLocation
from app.domain.exceptions import LocationProviderError
from app.infrastructure.http_retry import request_with_rate_limit_retry

_GEOCODING_URL = "https://maps.googleapis.com/maps/api/geocode/json"
_PLACE_TYPES = ("neighborhood", "sublocality", "locality")


class GoogleGeocodingAdapter:
    """Resolve a neighborhood or locality using Google Geocoding."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 10.0,
        language_code: str = "es",
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._language_code = language_code
        self._max_retries = max_retries
        self._client = client

    async def resolve(self, location: GeoLocation) -> str | None:
        if not self._api_key:
            raise LocationProviderError("GOOGLE_MAPS_API_KEY is not configured.")

        params = {
            "latlng": f"{location.latitude},{location.longitude}",
            "language": self._language_code,
            "key": self._api_key,
        }
        response = await self._get(params)
        data = self._decode(response)
        if data.get("status") != "OK":
            status = data.get("status", "UNKNOWN")
            if status == "ZERO_RESULTS":
                return None
            raise LocationProviderError(
                f"Google Geocoding returned status {status}."
            )

        for result in data.get("results", []):
            place = self._extract_place(result)
            if place:
                return place
        return None

    async def _get(self, params: dict[str, str]) -> httpx.Response:
        try:
            if self._client is not None:
                return await request_with_rate_limit_retry(
                    lambda: self._client.get(_GEOCODING_URL, params=params),
                    max_retries=self._max_retries,
                )
            async with httpx.AsyncClient(
                timeout=self._timeout_seconds
            ) as client:
                return await request_with_rate_limit_retry(
                    lambda: client.get(_GEOCODING_URL, params=params),
                    max_retries=self._max_retries,
                )
        except httpx.HTTPError as exc:
            raise LocationProviderError(
                f"Google Geocoding request failed: {exc}"
            ) from exc

    @staticmethod
    def _decode(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            detail = response.text[:500] if response.text else "no response body"
            if response.status_code == 429:
                raise LocationProviderError(
                    "Google Geocoding rate limit exceeded after retries."
                )
            raise LocationProviderError(
                f"Google Geocoding returned HTTP {response.status_code}: {detail}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise LocationProviderError(
                "Google Geocoding returned a non-JSON response."
            ) from exc
        if not isinstance(data, dict):
            raise LocationProviderError(
                "Google Geocoding returned an unexpected payload."
            )
        return data

    @classmethod
    def _extract_place(cls, result: Any) -> str | None:
        if not isinstance(result, dict):
            return None
        components = result.get("address_components")
        if not isinstance(components, list):
            return None

        for place_type in _PLACE_TYPES:
            for component in components:
                if not isinstance(component, dict):
                    continue
                types = component.get("types")
                name = component.get("long_name")
                if (
                    isinstance(types, list)
                    and place_type in types
                    and isinstance(name, str)
                    and name.strip()
                ):
                    return name.strip()
        return None
