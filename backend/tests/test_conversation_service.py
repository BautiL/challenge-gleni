"""Tests for adopter-context updates."""

from __future__ import annotations

import unittest
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.application.services.conversation_service import (
    AdopterContextPatch,
    ConversationService,
)
from app.domain import (
    AgentProfile,
    Conversation,
    DwellingType,
    GeoLocation,
    HouseholdProfile,
)
from tests.fakes import (
    InMemoryAgentProfileRepository,
    InMemoryConversationRepository,
    InMemoryUnitOfWork,
)


class _FakeLocationResolver:
    def __init__(self, place: str | None) -> None:
        self.place = place
        self.locations: list[GeoLocation] = []

    async def resolve(self, location: GeoLocation) -> str | None:
        self.locations.append(location)
        return self.place


class ConversationServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_resolves_location_when_reference_is_missing(self) -> None:
        conversation = Conversation(
            id=1,
            user_id=7,
            agent_profile_id=1,
        )
        conversations = InMemoryConversationRepository([conversation])
        resolver = _FakeLocationResolver("Palermo")
        service = self._build_service(conversations, resolver)

        updated = await service.update_context(
            1,
            user_id=7,
            patch=AdopterContextPatch(
                location=GeoLocation(latitude=-34.58, longitude=-58.43),
                set_location=True,
            ),
        )

        assert updated.adopter_context.location is not None
        self.assertEqual(
            updated.adopter_context.location.neighborhood_or_city, "Palermo"
        )
        self.assertEqual(resolver.locations, [GeoLocation(-34.58, -58.43)])

    async def test_keeps_user_reference_without_resolving(self) -> None:
        conversation = Conversation(
            id=1,
            user_id=7,
            agent_profile_id=1,
        )
        conversations = InMemoryConversationRepository([conversation])
        resolver = _FakeLocationResolver("Palermo")
        service = self._build_service(conversations, resolver)

        updated = await service.update_context(
            1,
            user_id=7,
            patch=AdopterContextPatch(
                location=GeoLocation(
                    latitude=-34.58,
                    longitude=-58.43,
                    neighborhood_or_city="CABA",
                ),
                set_location=True,
            ),
        )

        assert updated.adopter_context.location is not None
        self.assertEqual(
            updated.adopter_context.location.neighborhood_or_city, "CABA"
        )
        self.assertEqual(resolver.locations, [])

    async def test_household_update_clears_stale_rolling_summary(self) -> None:
        conversation = Conversation(
            id=1,
            user_id=7,
            agent_profile_id=1,
            rolling_summary="El adoptante vive en departamento pequeño.",
        )
        conversations = InMemoryConversationRepository([conversation])
        service = self._build_service(
            conversations,
            _FakeLocationResolver(None),
        )

        updated = await service.update_context(
            1,
            user_id=7,
            patch=AdopterContextPatch(
                household=HouseholdProfile(
                    dwelling_type=DwellingType.HOUSE_WITH_YARD
                ),
                set_household=True,
            ),
        )

        self.assertIsNone(updated.rolling_summary)

    @staticmethod
    def _build_service(
        conversations: InMemoryConversationRepository,
        resolver: _FakeLocationResolver,
    ) -> ConversationService:
        profiles = InMemoryAgentProfileRepository(
            [
                AgentProfile(
                    name="adoption-agent",
                    system_prompt="test",
                    model_name="test",
                )
            ]
        )

        @asynccontextmanager
        async def unit_of_work_factory() -> AsyncIterator[InMemoryUnitOfWork]:
            yield InMemoryUnitOfWork(
                conversations=conversations,
                agent_profiles=profiles,
            )

        return ConversationService(
            unit_of_work_factory,
            default_agent_profile_name="adoption-agent",
            location_resolver=resolver,
        )


if __name__ == "__main__":
    unittest.main()
