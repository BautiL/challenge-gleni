"""Unit tests for Google reverse geocoding."""

from __future__ import annotations

import unittest
from typing import Any

import httpx

from app.domain import GeoLocation
from app.domain.exceptions import LocationProviderError
from app.infrastructure.maps.google_geocoding_adapter import GoogleGeocodingAdapter

_LOCATION = GeoLocation(latitude=-34.6037, longitude=-58.3816)


class _FakeClient:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def get(
        self, url: str, *, params: dict[str, str]
    ) -> httpx.Response:
        self.calls.append({"url": url, "params": params})
        return self.response


def _result(*components: tuple[str, str]) -> dict[str, Any]:
    return {
        "address_components": [
            {"long_name": name, "types": [place_type]}
            for place_type, name in components
        ]
    }


class GoogleGeocodingAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_prefers_neighborhood_over_locality(self) -> None:
        response = httpx.Response(
            200,
            json={
                "status": "OK",
                "results": [
                    _result(
                        ("locality", "Buenos Aires"),
                        ("neighborhood", "San Nicolás"),
                    )
                ],
            },
        )
        client = _FakeClient(response)
        adapter = GoogleGeocodingAdapter(
            api_key="test-key",
            client=client,  # type: ignore[arg-type]
        )

        place = await adapter.resolve(_LOCATION)

        self.assertEqual(place, "San Nicolás")
        self.assertIn("geocode/json", client.calls[0]["url"])
        self.assertEqual(
            client.calls[0]["params"]["latlng"], "-34.6037,-58.3816"
        )
        self.assertEqual(client.calls[0]["params"]["key"], "test-key")

    async def test_falls_back_to_locality(self) -> None:
        response = httpx.Response(
            200,
            json={
                "status": "OK",
                "results": [_result(("locality", "Córdoba"))],
            },
        )
        adapter = GoogleGeocodingAdapter(
            api_key="test-key",
            client=_FakeClient(response),  # type: ignore[arg-type]
        )

        self.assertEqual(await adapter.resolve(_LOCATION), "Córdoba")

    async def test_returns_none_when_coordinates_are_unknown(self) -> None:
        adapter = GoogleGeocodingAdapter(
            api_key="test-key",
            client=_FakeClient(
                httpx.Response(200, json={"status": "ZERO_RESULTS", "results": []})
            ),  # type: ignore[arg-type]
        )

        self.assertIsNone(await adapter.resolve(_LOCATION))

    async def test_provider_error_raises_domain_error(self) -> None:
        adapter = GoogleGeocodingAdapter(
            api_key="test-key",
            client=_FakeClient(
                httpx.Response(200, json={"status": "REQUEST_DENIED"})
            ),  # type: ignore[arg-type]
        )

        with self.assertRaises(LocationProviderError):
            await adapter.resolve(_LOCATION)


if __name__ == "__main__":
    unittest.main()
