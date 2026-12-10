"""Unit tests for the domain layer (stdlib unittest, also collectable by pytest)."""

import unittest
from decimal import Decimal

from app.domain import (
    AdopterContext,
    AdoptionCenter,
    AgentProfile,
    CareGuideline,
    Conversation,
    DwellingType,
    GeoLocation,
    HouseholdProfile,
    Message,
    Role,
    Scope,
    SocialAdoptionAccount,
    SocialPlatform,
    Species,
    TokenUsage,
    ToolCapability,
    ToolInvocation,
    ToolInvocationStatus,
)


class GeoLocationTests(unittest.TestCase):
    def test_builds_with_optional_reference(self) -> None:
        location = GeoLocation(19.4326, -99.1332, "CDMX")
        self.assertEqual(location.neighborhood_or_city, "CDMX")

    def test_rejects_out_of_range_coordinates(self) -> None:
        with self.assertRaises(ValueError):
            GeoLocation(90.1, 0.0)
        with self.assertRaises(ValueError):
            GeoLocation(0.0, -180.1)


class HouseholdProfileTests(unittest.TestCase):
    def test_all_fields_are_optional(self) -> None:
        self.assertEqual(HouseholdProfile(), HouseholdProfile())

    def test_rejects_impossible_daily_hours(self) -> None:
        with self.assertRaises(ValueError):
            HouseholdProfile(daily_hours_alone=25)


class AdopterContextTests(unittest.TestCase):
    def test_has_coordinates(self) -> None:
        self.assertFalse(AdopterContext().has_coordinates())
        self.assertTrue(
            AdopterContext(location=GeoLocation(10.0, 20.0)).has_coordinates()
        )


class ConversationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conversation = Conversation(user_id=1, agent_profile_id=10)

    def test_adds_messages_in_order(self) -> None:
        first = Message(sequence_number=1, role=Role.USER, content="Hola")
        second = Message(sequence_number=2, role=Role.ASSISTANT, content="¿Buscas perro o gato?")
        self.conversation.add_message(first)
        self.conversation.add_message(second)
        self.assertEqual([m.sequence_number for m in self.conversation.messages], [1, 2])

    def test_updates_context_immutably(self) -> None:
        location = GeoLocation(19.4326, -99.1332, "CDMX")
        household = HouseholdProfile(dwelling_type=DwellingType.LARGE_APARTMENT)
        self.conversation.update_location(location)
        self.conversation.update_household(household)
        self.assertEqual(self.conversation.adopter_context.location, location)
        self.assertEqual(self.conversation.adopter_context.household, household)

    def test_updates_rolling_summary(self) -> None:
        self.conversation.update_summary("Adoptante en CDMX buscando gato.")
        self.assertEqual(self.conversation.rolling_summary, "Adoptante en CDMX buscando gato.")


class TokenUsageTests(unittest.TestCase):
    def test_total_tokens(self) -> None:
        usage = TokenUsage(prompt_tokens=120, completion_tokens=30)
        self.assertEqual(usage.total_tokens(), 150)

    def test_rejects_negative_values(self) -> None:
        with self.assertRaises(ValueError):
            TokenUsage(prompt_tokens=-1, completion_tokens=0)
        with self.assertRaises(ValueError):
            TokenUsage(prompt_tokens=0, completion_tokens=0, estimated_cost=Decimal("-0.1"))


class ToolCapabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capability = ToolCapability(
            name="find_adoption_centers",
            description="Find nearby adoption centers",
            parameters_schema={"type": "object"},
            required_scopes=frozenset({Scope.FIND_ADOPTION_CENTERS}),
            requires_user_approval=True,
        )

    def test_authorized_when_all_scopes_present(self) -> None:
        self.assertTrue(
            self.capability.is_authorized(
                [Scope.FIND_ADOPTION_CENTERS, Scope.QUERY_PET_CARE]
            )
        )

    def test_not_authorized_when_scope_missing(self) -> None:
        self.assertFalse(self.capability.is_authorized([Scope.LIST_SOCIAL_ACCOUNTS]))
        self.assertFalse(self.capability.is_authorized([]))


class AgentProfileTests(unittest.TestCase):
    def setUp(self) -> None:
        self.capability = ToolCapability(
            name="find_adoption_centers",
            description="Find nearby adoption centers",
            required_scopes=frozenset({Scope.FIND_ADOPTION_CENTERS}),
        )
        self.profile = AgentProfile(
            name="adoption-agent",
            system_prompt="You help people adopt pets.",
            model_name="gpt-4o",
            capabilities=[self.capability],
        )

    def test_filters_capabilities_by_user_scope(self) -> None:
        allowed = self.profile.get_allowed_capabilities([Scope.FIND_ADOPTION_CENTERS])
        self.assertEqual(allowed, [self.capability])
        self.assertEqual(self.profile.get_allowed_capabilities([]), [])

    def test_rejects_temperature_out_of_range(self) -> None:
        with self.assertRaises(ValueError):
            AgentProfile(name="a", system_prompt="s", model_name="m", temperature=2.5)


class ToolInvocationTests(unittest.TestCase):
    def test_happy_path_lifecycle(self) -> None:
        invocation = ToolInvocation(
            tool_call_id="call_1",
            tool_name="find_adoption_centers",
            arguments={"radius_meters": 5000},
        )
        self.assertIs(invocation.status, ToolInvocationStatus.PENDING)
        invocation.approve()
        self.assertIs(invocation.status, ToolInvocationStatus.APPROVED)
        invocation.complete({"centers": 3}, latency_ms=42)
        self.assertIs(invocation.status, ToolInvocationStatus.EXECUTED)
        self.assertEqual(invocation.output_payload, {"centers": 3})
        self.assertEqual(invocation.latency_ms, 42)

    def test_failure_lifecycle(self) -> None:
        invocation = ToolInvocation(
            tool_call_id="call_2", tool_name="find_adoption_centers", arguments={}
        )
        invocation.fail({"error": "timeout"}, latency_ms=10_000)
        self.assertIs(invocation.status, ToolInvocationStatus.FAILED)
        self.assertEqual(invocation.output_payload, {"error": "timeout"})

    def test_rejection_lifecycle(self) -> None:
        invocation = ToolInvocation(
            tool_call_id="call_3", tool_name="find_adoption_centers", arguments={}
        )
        invocation.reject()
        self.assertIs(invocation.status, ToolInvocationStatus.REJECTED)


class MessageTests(unittest.TestCase):
    def test_has_tool_calls(self) -> None:
        plain = Message(sequence_number=1, role=Role.USER, content="Hola")
        self.assertFalse(plain.has_tool_calls())

        invocation = ToolInvocation(
            tool_call_id="call_1", tool_name="find_adoption_centers", arguments={}
        )
        with_tools = Message(
            sequence_number=2, role=Role.ASSISTANT, tool_invocations=[invocation]
        )
        self.assertTrue(with_tools.has_tool_calls())


class ReadModelTests(unittest.TestCase):
    def setUp(self) -> None:
        self.location = GeoLocation(19.4326, -99.1332, "CDMX")

    def test_adoption_center_rejects_negative_distance_and_bad_rating(self) -> None:
        with self.assertRaises(ValueError):
            AdoptionCenter(
                external_place_id="p1",
                name="Refugio",
                address="Calle 1",
                location=self.location,
                distance_km=-1,
                maps_url="https://maps.google.com/?cid=1",
            )
        with self.assertRaises(ValueError):
            AdoptionCenter(
                external_place_id="p1",
                name="Refugio",
                address="Calle 1",
                location=self.location,
                distance_km=1,
                maps_url="https://maps.google.com/?cid=1",
                rating=5.5,
            )

    def test_social_account_defaults(self) -> None:
        account = SocialAdoptionAccount(
            platform=SocialPlatform.INSTAGRAM,
            handle="@patitas",
            display_name="Patitas",
            profile_url="https://instagram.com/patitas",
            zone="CDMX",
            species_focus=[Species.CAT],
        )
        self.assertTrue(account.is_active)
        self.assertFalse(account.is_verified)

    def test_care_guideline_is_a_frozen_read_model(self) -> None:
        guideline = CareGuideline(
            id="g1",
            species=Species.CAT,
            topic="Apartment living",
            content="Cats adapt well to apartments...",
            source="AAHA",
        )
        with self.assertRaises(AttributeError):
            guideline.topic = "Other"  # type: ignore[misc]


if __name__ == "__main__":
    unittest.main()
