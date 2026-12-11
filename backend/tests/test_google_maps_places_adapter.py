"""Unit tests for the Google Places veterinary adapter (no network)."""

from __future__ import annotations

import unittest
from typing import Any
from unittest.mock import AsyncMock, patch

import httpx

from app.domain import GeoLocation
from app.domain.exceptions import VeterinaryProviderError
from app.infrastructure.maps.google_maps_places_adapter import GoogleMapsPlacesAdapter

_ORIGIN = GeoLocation(latitude=19.4326, longitude=-99.1332)


class _FakeClient:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def post(
        self, url: str, *, json: dict[str, Any], headers: dict[str, str]
    ) -> httpx.Response:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.response


class _SequenceClient:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = iter(responses)
        self.calls = 0

    async def post(
        self, url: str, *, json: dict[str, Any], headers: dict[str, str]
    ) -> httpx.Response:
        self.calls += 1
        return next(self.responses)


def _place(
    place_id: str,
    name: str,
    latitude: float,
    longitude: float,
    *,
    open_now: bool | None = None,
    rating: float | None = None,
) -> dict[str, Any]:
    return {
        "id": place_id,
        "displayName": {"text": name, "languageCode": "es"},
        "formattedAddress": f"{name} address",
        "location": {"latitude": latitude, "longitude": longitude},
        "currentOpeningHours": {"openNow": open_now},
        "rating": rating,
        "nationalPhoneNumber": "555-0100",
        "googleMapsUri": f"https://maps.google.com/?cid={place_id}",
    }


class GoogleMapsPlacesAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_maps_and_sorts_results_by_distance(self) -> None:
        response = httpx.Response(
            200,
            json={
                "places": [
                    _place("far", "Lejano", 19.55, -99.20, rating=3.5),
                    _place("near", "Cercano", 19.4327, -99.1333, open_now=True),
                ]
            },
        )
        client = _FakeClient(response)
        adapter = GoogleMapsPlacesAdapter(
            api_key="test-key", client=client  # type: ignore[arg-type]
        )

        clinics = await adapter.find_nearby(_ORIGIN, 5000, 5)

        self.assertEqual([clinic.name for clinic in clinics], ["Cercano", "Lejano"])
        self.assertLess(clinics[0].distance_km, clinics[1].distance_km)
        self.assertTrue(clinics[0].is_open_now)
        self.assertEqual(clinics[1].rating, 3.5)
        self.assertEqual(clinics[0].phone_number, "555-0100")
        self.assertEqual(clinics[0].external_place_id, "near")

        sent = client.calls[0]
        self.assertIn("places:searchNearby", sent["url"])
        self.assertEqual(sent["headers"]["X-Goog-Api-Key"], "test-key")
        self.assertEqual(sent["json"]["includedTypes"], ["veterinary_care"])
        circle = sent["json"]["locationRestriction"]["circle"]
        self.assertEqual(circle["center"]["latitude"], _ORIGIN.latitude)
        self.assertEqual(circle["radius"], 5000.0)

    async def test_truncates_to_requested_limit(self) -> None:
        response = httpx.Response(
            200,
            json={
                "places": [
                    _place("a", "A", 19.4327, -99.1333),
                    _place("b", "B", 19.4330, -99.1335),
                    _place("c", "C", 19.4350, -99.1340),
                ]
            },
        )
        adapter = GoogleMapsPlacesAdapter(
            api_key="test-key", client=_FakeClient(response)  # type: ignore[arg-type]
        )

        clinics = await adapter.find_nearby(_ORIGIN, 5000, 2)

        self.assertEqual(len(clinics), 2)

    async def test_skips_malformed_places(self) -> None:
        response = httpx.Response(
            200,
            json={
                "places": [
                    {"id": "broken"},
                    _place("ok", "Válido", 19.4327, -99.1333),
                ]
            },
        )
        adapter = GoogleMapsPlacesAdapter(
            api_key="test-key", client=_FakeClient(response)  # type: ignore[arg-type]
        )

        clinics = await adapter.find_nearby(_ORIGIN, 5000, 5)

        self.assertEqual([clinic.name for clinic in clinics], ["Válido"])

    async def test_provider_error_raises_domain_error(self) -> None:
        adapter = GoogleMapsPlacesAdapter(
            api_key="test-key",
            client=_FakeClient(httpx.Response(500, text="boom")),  # type: ignore[arg-type]
        )

        with self.assertRaises(VeterinaryProviderError):
            await adapter.find_nearby(_ORIGIN, 5000, 5)

    async def test_rate_limit_retries_then_returns_provider_error(self) -> None:
        client = _SequenceClient(
            [
                httpx.Response(429, headers={"Retry-After": "0"}),
                httpx.Response(429, headers={"Retry-After": "0"}),
                httpx.Response(429, headers={"Retry-After": "0"}),
            ]
        )
        adapter = GoogleMapsPlacesAdapter(
            api_key="test-key",
            max_retries=2,
            client=client,  # type: ignore[arg-type]
        )

        with patch(
            "app.infrastructure.http_retry.asyncio.sleep",
            new_callable=AsyncMock,
        ):
            with self.assertRaisesRegex(
                VeterinaryProviderError, "rate limit exceeded"
            ):
                await adapter.find_nearby(_ORIGIN, 5000, 5)

        self.assertEqual(client.calls, 3)

    async def test_missing_api_key_raises_domain_error(self) -> None:
        adapter = GoogleMapsPlacesAdapter(api_key="")

        with self.assertRaises(VeterinaryProviderError):
            await adapter.find_nearby(_ORIGIN, 5000, 5)

    async def test_zero_limit_returns_empty_without_calling_provider(self) -> None:
        client = _FakeClient(httpx.Response(200, json={"places": []}))
        adapter = GoogleMapsPlacesAdapter(
            api_key="test-key", client=client  # type: ignore[arg-type]
        )

        self.assertEqual(await adapter.find_nearby(_ORIGIN, 5000, 0), [])
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
