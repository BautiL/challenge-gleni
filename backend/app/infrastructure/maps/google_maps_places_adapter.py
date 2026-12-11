"""Google Places (New) adapter for the ``VeterinaryClinicFinderPort``.

It calls ``places:searchNearby`` with the adopter's coordinates and maps each
result to the domain ``VeterinaryClinic`` read model, computing the distance from
the supplied location. No Google type leaks outside this module.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import httpx

from app.domain import GeoLocation, VeterinaryClinic
from app.domain.exceptions import VeterinaryProviderError
from app.infrastructure.http_retry import request_with_rate_limit_retry

_SEARCH_NEARBY_URL = "https://places.googleapis.com/v1/places:searchNearby"
_EARTH_RADIUS_METERS = 6_371_000.0
_MAX_RESULTS = 20
_DEFAULT_INCLUDED_TYPES: tuple[str, ...] = ("veterinary_care",)


class GoogleMapsPlacesAdapter:
    """``VeterinaryClinicFinderPort`` implementation backed by Google Places."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 10.0,
        language_code: str = "es",
        included_types: Sequence[str] = _DEFAULT_INCLUDED_TYPES,
        max_retries: int = 2,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        if not included_types:
            raise ValueError("included_types must contain at least one place type")
        if max_retries < 0:
            raise ValueError("max_retries cannot be negative")
        self._api_key = api_key.strip()
        self._timeout_seconds = timeout_seconds
        self._language_code = language_code
        self._included_types = tuple(included_types)
        self._max_retries = max_retries
        self._client = client

    async def find_nearby(
        self, location: GeoLocation, radius_meters: int, limit: int
    ) -> list[VeterinaryClinic]:
        """Return nearby veterinary clinics, nearest first."""
        if not self._api_key:
            raise VeterinaryProviderError(
                "GOOGLE_MAPS_API_KEY is not configured."
            )
        if radius_meters <= 0:
            raise ValueError("radius_meters must be positive")
        if limit <= 0:
            return []

        payload = self._build_payload(location, radius_meters, limit)
        response = await self._post(payload)
        data = self._decode(response)
        veterinarians = [
            veterinarian
            for place in data.get("places", [])
            if (
                veterinarian := self._to_veterinary_clinic(place, location)
            ) is not None
        ]
        veterinarians.sort(key=lambda clinic: clinic.distance_km)
        return veterinarians[:limit]

    def _build_payload(
        self, location: GeoLocation, radius_meters: int, limit: int
    ) -> dict[str, Any]:
        return {
            "includedTypes": list(self._included_types),
            "maxResultCount": min(limit, _MAX_RESULTS),
            "languageCode": self._language_code,
            "locationRestriction": {
                "circle": {
                    "center": {
                        "latitude": location.latitude,
                        "longitude": location.longitude,
                    },
                    "radius": float(radius_meters),
                }
            },
        }

    async def _post(self, payload: dict[str, Any]) -> httpx.Response:
        headers = {
            "Content-Type": "application/json",
            "X-Goog-Api-Key": self._api_key,
            "X-Goog-FieldMask": (
                "places.id,places.displayName,places.formattedAddress,"
                "places.location,places.currentOpeningHours.openNow,"
                "places.rating,places.nationalPhoneNumber,places.googleMapsUri"
            ),
        }
        try:
            if self._client is not None:
                return await request_with_rate_limit_retry(
                    lambda: self._client.post(
                        _SEARCH_NEARBY_URL, json=payload, headers=headers
                    ),
                    max_retries=self._max_retries,
                )
            async with httpx.AsyncClient(timeout=self._timeout_seconds) as client:
                return await request_with_rate_limit_retry(
                    lambda: client.post(
                        _SEARCH_NEARBY_URL, json=payload, headers=headers
                    ),
                    max_retries=self._max_retries,
                )
        except httpx.HTTPError as exc:
            raise VeterinaryProviderError(
                f"Google Places request failed: {exc}"
            ) from exc

    @staticmethod
    def _decode(response: httpx.Response) -> dict[str, Any]:
        if response.status_code != 200:
            detail = response.text[:500] if response.text else "no response body"
            if response.status_code == 429:
                raise VeterinaryProviderError(
                    "Google Places rate limit exceeded after retries."
                )
            raise VeterinaryProviderError(
                f"Google Places returned HTTP {response.status_code}: {detail}"
            )
        try:
            data = response.json()
        except ValueError as exc:
            raise VeterinaryProviderError(
                "Google Places returned a non-JSON response."
            ) from exc
        if not isinstance(data, dict):
            raise VeterinaryProviderError(
                "Google Places returned an unexpected payload."
            )
        return data

    @classmethod
    def _to_veterinary_clinic(
        cls, place: Any, origin: GeoLocation
    ) -> VeterinaryClinic | None:
        if not isinstance(place, dict):
            return None
        place_id = place.get("id")
        display_name = place.get("displayName")
        name = display_name.get("text") if isinstance(display_name, dict) else None
        raw_location = place.get("location")
        if not place_id or not name or not isinstance(raw_location, dict):
            return None
        latitude = raw_location.get("latitude")
        longitude = raw_location.get("longitude")
        if not isinstance(latitude, (int, float)) or not isinstance(
            longitude, (int, float)
        ):
            return None

        clinic_location = GeoLocation(
            latitude=float(latitude),
            longitude=float(longitude),
        )
        distance_km = (
            cls._haversine_meters(
                origin.latitude,
                origin.longitude,
                clinic_location.latitude,
                clinic_location.longitude,
            )
            / 1000.0
        )
        opening_hours = place.get("currentOpeningHours")
        is_open_now = (
            opening_hours.get("openNow")
            if isinstance(opening_hours, dict)
            else None
        )
        rating = place.get("rating")
        maps_url = place.get("googleMapsUri") or (
            "https://www.google.com/maps/search/?api=1"
            f"&query={clinic_location.latitude},{clinic_location.longitude}"
            f"&query_place_id={place_id}"
        )
        return VeterinaryClinic(
            external_place_id=str(place_id),
            name=str(name),
            address=str(place.get("formattedAddress") or ""),
            location=clinic_location,
            distance_km=distance_km,
            maps_url=str(maps_url),
            is_open_now=is_open_now if isinstance(is_open_now, bool) else None,
            rating=float(rating) if isinstance(rating, (int, float)) else None,
            phone_number=place.get("nationalPhoneNumber"),
        )

    @staticmethod
    def _haversine_meters(
        latitude_a: float,
        longitude_a: float,
        latitude_b: float,
        longitude_b: float,
    ) -> float:
        lat_a = math.radians(latitude_a)
        lat_b = math.radians(latitude_b)
        delta_lat = lat_b - lat_a
        delta_lon = math.radians(longitude_b - longitude_a)
        half_chord = (
            math.sin(delta_lat / 2) ** 2
            + math.cos(lat_a) * math.cos(lat_b) * math.sin(delta_lon / 2) ** 2
        )
        return 2 * _EARTH_RADIUS_METERS * math.asin(math.sqrt(min(1.0, half_chord)))
