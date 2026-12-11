"""Unit tests for ``PetAdoptionToolExecutor``."""

import asyncio
import unittest

from app.domain import (
    CareGuideline,
    GeoLocation,
    HouseholdProfile,
    SocialAdoptionAccount,
    Species,
    ToolExecutionContext,
    ToolInvocation,
    VeterinaryClinic,
)
from app.domain.enums import DwellingType, SocialPlatform
from app.domain.exceptions import VeterinaryProviderError
from app.infrastructure.ai.tool_executor import PetAdoptionToolExecutor


class FakeFinder:
    def __init__(self, clinics=()) -> None:
        self.clinics = list(clinics)
        self.calls = []

    async def find_nearby(self, location, radius_meters, limit):
        self.calls.append((location, radius_meters, limit))
        return self.clinics[:limit]


class FakeSocialAccounts:
    def __init__(self, accounts=()) -> None:
        self.accounts = list(accounts)
        self.calls = []

    async def find_by_zone_and_species(self, zone, species):
        self.calls.append((zone, species))
        return self.accounts


class FakeSocialSearch:
    def __init__(self, accounts=()) -> None:
        self.accounts = list(accounts)
        self.calls = []

    async def search_accounts(self, zone, species, limit):
        self.calls.append((zone, species, limit))
        return self.accounts[:limit]


class FakePetCare:
    def __init__(self, guidelines=()) -> None:
        self.guidelines = list(guidelines)
        self.calls = []
        self.saved = []

    async def search_guidelines(self, query, species, household):
        self.calls.append((query, species, household))
        return self.guidelines

    async def save_guidelines(self, guidelines):
        self.saved.extend(guidelines)


class FakePetCareSearch:
    def __init__(self, guidelines=()) -> None:
        self.guidelines = list(guidelines)
        self.calls = []

    async def search_guidelines(self, query, species, limit):
        self.calls.append((query, species, limit))
        return self.guidelines[:limit]


def _executor(
    *,
    finder=None,
    accounts=None,
    social_search=None,
    knowledge=None,
    pet_care_search=None,
) -> PetAdoptionToolExecutor:
    return PetAdoptionToolExecutor(
        social_accounts=accounts or FakeSocialAccounts(),
        social_account_search=social_search,
        pet_care_knowledge=knowledge or FakePetCare(),
        veterinary_clinic_finder=finder,
        pet_care_search=pet_care_search,
    )


class FindVeterinariansTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_session_location(self) -> None:
        executor = _executor(finder=FakeFinder())

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="find_veterinarians",
                arguments={"radius_meters": None, "limit": None, "open_now": None},
            ),
            ToolExecutionContext(),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "LOCATION_REQUIRED")

    async def test_reports_unconfigured_finder(self) -> None:
        executor = _executor(finder=None)

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="find_veterinarians",
                arguments={"radius_meters": None, "limit": None, "open_now": None},
            ),
            ToolExecutionContext(location=GeoLocation(19.4, -99.1, "CDMX")),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "FINDER_UNAVAILABLE")

    async def test_logs_veterinary_provider_failures(self) -> None:
        class FailingFinder:
            async def find_nearby(self, location, radius_meters, limit):
                raise VeterinaryProviderError(
                    "Google Places returned HTTP 403: API key rejected"
                )

        executor = _executor(finder=FailingFinder())
        invocation = ToolInvocation(
            tool_call_id="c1",
            tool_name="find_veterinarians",
            arguments={"radius_meters": None, "limit": None, "open_now": None},
        )

        with self.assertLogs(
            "app.infrastructure.ai.tool_executor", level="WARNING"
        ) as captured_logs:
            result = await executor.execute(
                invocation,
                ToolExecutionContext(location=GeoLocation(19.4, -99.1, "CDMX")),
            )

        self.assertFalse(result.succeeded)
        self.assertIn("Google Places returned HTTP 403", result.output["message"])
        self.assertIn("Google Places returned HTTP 403", captured_logs.output[0])

    async def test_maps_veterinarians_and_filters_open_now(self) -> None:
        location = GeoLocation(19.4, -99.1, "CDMX")
        open_clinic = VeterinaryClinic(
            external_place_id="p1",
            name="Patitas",
            address="Calle 1",
            location=location,
            distance_km=1.234,
            maps_url="https://maps/1",
            is_open_now=True,
            rating=4.5,
            phone_number="555",
        )
        closed_clinic = VeterinaryClinic(
            external_place_id="p2",
            name="Huellitas",
            address="Calle 2",
            location=location,
            distance_km=2.5,
            maps_url="https://maps/2",
            is_open_now=False,
        )
        finder = FakeFinder([open_clinic, closed_clinic])
        executor = _executor(finder=finder)

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="find_veterinarians",
                arguments={"radius_meters": 1000, "limit": 5, "open_now": True},
            ),
            ToolExecutionContext(location=location),
        )

        self.assertTrue(result.succeeded)
        self.assertEqual(result.output["count"], 1)
        self.assertEqual(result.output["veterinarians"][0]["name"], "Patitas")
        self.assertEqual(result.output["veterinarians"][0]["distance_km"], 1.23)
        self.assertEqual(finder.calls[0][0], location)
        self.assertEqual(finder.calls[0][1:], (1000, 5))
        self.assertGreaterEqual(result.latency_ms, 0)

    async def test_rejects_out_of_range_radius(self) -> None:
        executor = _executor(finder=FakeFinder())

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="find_veterinarians",
                arguments={"radius_meters": 100, "limit": 5, "open_now": None},
            ),
            ToolExecutionContext(location=GeoLocation(19.4, -99.1, "CDMX")),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "INVALID_ARGUMENTS")

    async def test_rejects_non_integer_limit(self) -> None:
        executor = _executor(finder=FakeFinder())

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="find_veterinarians",
                arguments={"radius_meters": None, "limit": "5", "open_now": None},
            ),
            ToolExecutionContext(location=GeoLocation(19.4, -99.1, "CDMX")),
        )

        self.assertEqual(result.output["error"], "INVALID_ARGUMENTS")


class ListSocialAccountsTests(unittest.IsolatedAsyncioTestCase):
    async def test_falls_back_to_session_zone(self) -> None:
        account = SocialAdoptionAccount(
            platform=SocialPlatform.INSTAGRAM,
            handle="@patitas",
            display_name="Patitas",
            profile_url="https://instagram.com/patitas",
            zone="CDMX",
            species_focus=[Species.CAT],
            is_verified=True,
        )
        accounts = FakeSocialAccounts([account])
        executor = _executor(accounts=accounts)

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="list_social_accounts",
                arguments={"zone": None, "species": "CAT"},
            ),
            ToolExecutionContext(location=GeoLocation(19.4, -99.1, "CDMX")),
        )

        self.assertTrue(result.succeeded)
        self.assertEqual(accounts.calls, [("CDMX", Species.CAT)])
        self.assertEqual(result.output["count"], 1)
        self.assertEqual(result.output["accounts"][0]["platform"], "INSTAGRAM")
        self.assertEqual(result.output["accounts"][0]["species_focus"], ["CAT"])

    async def test_searches_public_accounts_when_database_has_no_matches(self) -> None:
        location = GeoLocation(19.4, -99.1, "CDMX")
        account = SocialAdoptionAccount(
            platform=SocialPlatform.INSTAGRAM,
            handle="@adopciones",
            display_name="Adopciones",
            profile_url="https://instagram.com/adopciones",
            zone="CDMX",
            species_focus=[Species.DOG],
        )
        accounts = FakeSocialAccounts()
        search = FakeSocialSearch([account])
        executor = _executor(accounts=accounts, social_search=search)

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="list_social_accounts",
                arguments={"zone": None, "species": "DOG"},
            ),
            ToolExecutionContext(location=location),
        )

        self.assertTrue(result.succeeded)
        self.assertEqual(search.calls, [("CDMX", Species.DOG, 5)])
        self.assertEqual(result.output["source"], "public_web_search")
        self.assertEqual(result.output["accounts"][0]["profile_url"], account.profile_url)

    async def test_reports_when_public_search_is_not_configured(self) -> None:
        executor = _executor()

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="list_social_accounts",
                arguments={"zone": "CABA", "species": None},
            ),
            ToolExecutionContext(),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "SEARCH_UNAVAILABLE")

    async def test_rejects_unknown_species(self) -> None:
        executor = _executor()

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="list_social_accounts",
                arguments={"zone": "CDMX", "species": "DRAGON"},
            ),
            ToolExecutionContext(),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "INVALID_ARGUMENTS")


class QueryPetCareTests(unittest.IsolatedAsyncioTestCase):
    async def test_injects_household_and_caps_results(self) -> None:
        guidelines = [
            CareGuideline(
                id=f"g{index}",
                species=Species.CAT,
                topic="Apartment living",
                content="x" * 2000,
                source="AAHA",
            )
            for index in range(7)
        ]
        knowledge = FakePetCare(guidelines)
        household = HouseholdProfile(dwelling_type=DwellingType.SMALL_APARTMENT)
        executor = _executor(knowledge=knowledge)

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="query_pet_care",
                arguments={"query": "  gato  ", "species": "CAT"},
            ),
            ToolExecutionContext(household=household),
        )

        self.assertTrue(result.succeeded)
        self.assertEqual(knowledge.calls, [("gato", Species.CAT, household)])
        self.assertEqual(result.output["count"], 5)
        self.assertEqual(len(result.output["guidelines"]), 5)
        self.assertLessEqual(len(result.output["guidelines"][0]["content"]), 1200)

    async def test_searches_and_saves_guidelines_when_local_results_are_empty(self) -> None:
        discovered = CareGuideline(
            id="web-1",
            species=Species.DOG,
            topic="Cuidado del ovejero alemán",
            content="Ejercicio diario y entrenamiento positivo.",
            source="https://example.com/guia-ovejero-aleman",
        )
        knowledge = FakePetCare()
        search = FakePetCareSearch([discovered])
        executor = _executor(knowledge=knowledge, pet_care_search=search)

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="query_pet_care",
                arguments={
                    "query": "cuidados para un perro ovejero alemán",
                    "species": "DOG",
                },
            ),
            ToolExecutionContext(),
        )

        self.assertTrue(result.succeeded)
        self.assertEqual(search.calls, [
            ("cuidados para un perro ovejero alemán", Species.DOG, 5)
        ])
        self.assertEqual(knowledge.saved, [discovered])
        self.assertEqual(result.output["guidelines"][0]["source"], discovered.source)

    async def test_reports_when_local_and_public_care_search_are_unavailable(self) -> None:
        executor = _executor(knowledge=FakePetCare())

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="query_pet_care",
                arguments={"query": "cuidados de un perro", "species": "DOG"},
            ),
            ToolExecutionContext(),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "CARE_SEARCH_UNAVAILABLE")

    async def test_rejects_empty_query(self) -> None:
        executor = _executor()

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="query_pet_care",
                arguments={"query": "   ", "species": None},
            ),
            ToolExecutionContext(),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "INVALID_ARGUMENTS")

    async def test_rejects_overlong_query(self) -> None:
        executor = _executor()

        result = await executor.execute(
            ToolInvocation(
                tool_call_id="c1",
                tool_name="query_pet_care",
                arguments={"query": "x" * 501, "species": None},
            ),
            ToolExecutionContext(),
        )

        self.assertEqual(result.output["error"], "INVALID_ARGUMENTS")


class _ConcurrencyTracker:
    def __init__(self) -> None:
        self.active = 0
        self.max_active = 0

    async def run(self) -> None:
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.01)
        finally:
            self.active -= 1


class _TrackedSocialAccounts:
    def __init__(self, tracker: _ConcurrencyTracker) -> None:
        self._tracker = tracker

    async def find_by_zone_and_species(self, zone, species):
        await self._tracker.run()
        return []


class _TrackedPetCare:
    def __init__(self, tracker: _ConcurrencyTracker) -> None:
        self._tracker = tracker

    async def search_guidelines(self, query, species, household):
        await self._tracker.run()
        return []

    async def save_guidelines(self, guidelines):
        return None


class SharedSessionSafetyTests(unittest.IsolatedAsyncioTestCase):
    async def test_db_handlers_serialize_access_to_the_shared_session(self) -> None:
        tracker = _ConcurrencyTracker()
        executor = PetAdoptionToolExecutor(
            social_accounts=_TrackedSocialAccounts(tracker),
            social_account_search=FakeSocialSearch(),
            pet_care_knowledge=_TrackedPetCare(tracker),
            pet_care_search=FakePetCareSearch(
                [
                    CareGuideline(
                        id="web-concurrency",
                        species=Species.DOG,
                        topic="Cuidado canino",
                        content="Ejercicio diario.",
                        source="https://example.com/cuidado-canino",
                    )
                ]
            ),
        )
        invocations = [
            ToolInvocation(
                tool_call_id="c1",
                tool_name="list_social_accounts",
                arguments={"zone": "CDMX", "species": None},
            ),
            ToolInvocation(
                tool_call_id="c2",
                tool_name="query_pet_care",
                arguments={"query": "gato", "species": None},
            ),
        ]

        results = await asyncio.gather(
            *(
                executor.execute(invocation, ToolExecutionContext())
                for invocation in invocations
            )
        )

        self.assertTrue(all(result.succeeded for result in results))
        self.assertEqual(tracker.max_active, 1)


class UnknownToolTests(unittest.IsolatedAsyncioTestCase):
    async def test_returns_unknown_tool_error(self) -> None:
        executor = _executor()

        result = await executor.execute(
            ToolInvocation(tool_call_id="c1", tool_name="does_not_exist", arguments={}),
            ToolExecutionContext(),
        )

        self.assertFalse(result.succeeded)
        self.assertEqual(result.output["error"], "UNKNOWN_TOOL")


if __name__ == "__main__":
    unittest.main()
