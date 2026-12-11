from __future__ import annotations

import unittest
from typing import Any

import httpx

from app.domain import Species
from app.infrastructure.search import TavilyPetCareSearchAdapter


class _FakeClient:
    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.calls: list[dict[str, Any]] = []

    async def post(
        self, url: str, *, json: dict[str, Any], headers: dict[str, str]
    ) -> httpx.Response:
        self.calls.append({"url": url, "json": json, "headers": headers})
        return self.response


class TavilyPetCareSearchAdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_maps_sourced_results_to_care_guidelines(self) -> None:
        client = _FakeClient(
            httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Cuidados del ovejero alemán",
                            "url": "https://example.com/ovejero-aleman",
                            "content": "Ejercicio diario, entrenamiento y cepillado.",
                        },
                        {
                            "title": "Sin contenido",
                            "url": "https://example.com/sin-contenido",
                        },
                    ]
                },
            )
        )
        adapter = TavilyPetCareSearchAdapter(
            api_key="test-key", client=client  # type: ignore[arg-type]
        )

        guidelines = await adapter.search_guidelines(
            "cuidados de ovejero alemán", Species.DOG, 5
        )

        self.assertEqual(len(guidelines), 1)
        self.assertEqual(guidelines[0].species, Species.DOG)
        self.assertEqual(guidelines[0].source, "https://example.com/ovejero-aleman")
        self.assertIn("Ejercicio diario", guidelines[0].content)
        self.assertTrue(guidelines[0].id.startswith("web-"))
        sent = client.calls[0]
        self.assertEqual(sent["headers"]["Authorization"], "Bearer test-key")
        self.assertIn("ovejero alemán", sent["json"]["query"])
        self.assertEqual(sent["json"]["language"], "es")


if __name__ == "__main__":
    unittest.main()
