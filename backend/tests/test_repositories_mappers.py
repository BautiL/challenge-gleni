"""Unit tests for the ORM <-> domain mappers."""

import unittest
from decimal import Decimal

from app.domain import (
    AdopterContext,
    AgentProfile,
    CareGuideline,
    Conversation,
    GeoLocation,
    HouseholdProfile,
    Message,
    SocialAdoptionAccount,
    TokenUsage,
    ToolCapability,
    ToolInvocation,
)
from app.domain.enums import ConversationStatus, DwellingType, Role, Species, SocialPlatform, ToolInvocationStatus
from app.repositories.mappers import (
    AgentProfileMapper,
    CareGuidelineMapper,
    ConversationMapper,
    MessageMapper,
    SocialAdoptionAccountMapper,
    ToolInvocationMapper,
)
from app.repositories.models import (
    AgentProfileModel,
    CareGuidelineModel,
    ConversationModel,
    MessageModel,
    SocialAdoptionAccountModel,
    ToolInvocationModel,
)


class ConversationMapperTests(unittest.TestCase):
    def test_context_round_trip(self) -> None:
        context = AdopterContext(
            location=GeoLocation(19.4326, -99.1332, "CDMX"),
            household=HouseholdProfile(
                dwelling_type=DwellingType.LARGE_APARTMENT,
                has_children=True,
                has_other_pets=False,
                daily_hours_alone=6,
            ),
        )

        payload = ConversationMapper.context_to_dict(context)
        self.assertEqual(payload["location"]["latitude"], 19.4326)
        self.assertEqual(payload["household"]["dwelling_type"], DwellingType.LARGE_APARTMENT.value)

        self.assertEqual(ConversationMapper._to_adopter_context(payload), context)
        self.assertIsNone(ConversationMapper.context_to_dict(None))
        self.assertEqual(ConversationMapper._to_adopter_context(None), AdopterContext())

    def test_context_payload_restores_dwelling_enum(self) -> None:
        # JSONB stores the enum value as plain text; re-serializing the loaded
        # context must not fail with "'str' object has no attribute 'value'".
        payload = {
            "household": {
                "dwelling_type": "HOUSE_WITH_YARD",
                "has_children": False,
                "has_other_pets": True,
                "daily_hours_alone": 4,
            }
        }

        context = ConversationMapper._to_adopter_context(payload)
        household = context.household
        self.assertIsNotNone(household)
        assert household is not None
        self.assertIsInstance(household.dwelling_type, DwellingType)
        self.assertEqual(
            ConversationMapper.context_to_dict(context)["household"]["dwelling_type"],
            "HOUSE_WITH_YARD",
        )

    def test_to_domain_builds_aggregate_with_ordered_messages(self) -> None:
        first = MessageModel(sequence_number=1, role=Role.USER, content="Busco un perro")
        second = MessageModel(sequence_number=2, role=Role.ASSISTANT, content="Hablas conmigo")
        conversation_model = ConversationModel(
            id=10,
            user_id=7,
            agent_profile_id=3,
            status=ConversationStatus.ACTIVE,
            rolling_summary="Adoptante en CDMX buscando perro.",
            adopter_context=ConversationMapper.context_to_dict(
                AdopterContext(location=GeoLocation(19.4326, -99.1332, "CDMX"))
            ),
            messages=[second, first],
        )

        conversation = ConversationMapper.to_domain(conversation_model)

        self.assertEqual(conversation.id, 10)
        self.assertEqual(conversation.user_id, 7)
        self.assertEqual(conversation.status, ConversationStatus.ACTIVE)
        self.assertEqual(conversation.rolling_summary, "Adoptante en CDMX buscando perro.")
        self.assertEqual(len(conversation.messages), 2)
        self.assertEqual(conversation.messages[0].sequence_number, 1)
        self.assertEqual(conversation.messages[1].sequence_number, 2)

    def test_to_model_maps_domain_aggregate(self) -> None:
        context = AdopterContext(location=GeoLocation(19.4326, -99.1332, "CDMX"))
        conversation = Conversation(
            user_id=7,
            agent_profile_id=3,
            status=ConversationStatus.ACTIVE,
            adopter_context=context,
            messages=[Message(sequence_number=1, role=Role.USER, content="Hola")],
        )

        conversation_model = ConversationMapper.to_model(conversation)

        self.assertEqual(conversation_model.user_id, 7)
        self.assertEqual(conversation_model.status, ConversationStatus.ACTIVE)
        self.assertEqual(conversation_model.adopter_context, {
            "location": {"latitude": 19.4326, "longitude": -99.1332, "neighborhood_or_city": "CDMX"},
        })
        self.assertEqual(len(conversation_model.messages), 1)
        self.assertEqual(conversation_model.messages[0].content, "Hola")


class MessageMapperTests(unittest.TestCase):
    def test_token_usage_mapping(self) -> None:
        token_usage = TokenUsage(prompt_tokens=120, completion_tokens=30, estimated_cost=Decimal("0.002"))

        message = Message(
            sequence_number=1,
            role=Role.USER,
            content="Hola",
            token_usage=token_usage,
        )
        message_model = MessageMapper.to_model(message)
        self.assertEqual(message_model.prompt_tokens, 120)
        self.assertEqual(message_model.completion_tokens, 30)
        self.assertEqual(message_model.estimated_cost, Decimal("0.002"))

        domain_message = MessageMapper.to_domain(MessageModel(sequence_number=2, role=Role.ASSISTANT, content="Respuesta"))
        self.assertIsNone(domain_message.token_usage)

    def test_tool_invocation_round_trip(self) -> None:
        tool_invocation = ToolInvocation(
            tool_call_id="call_1",
            tool_name="find_adoption_centers",
            arguments={"radius_meters": 5000},
        )
        message_model = MessageModel(sequence_number=1, role=Role.ASSISTANT, content=None)
        invocation_model = ToolInvocationMapper.to_model(tool_invocation)

        self.assertEqual(invocation_model.tool_call_id, "call_1")
        self.assertEqual(invocation_model.arguments, {"radius_meters": 5000})
        self.assertEqual(invocation_model.status, ToolInvocationStatus.PENDING)

        domain_invocation = ToolInvocationMapper.to_domain(invocation_model)
        self.assertEqual(domain_invocation.tool_name, "find_adoption_centers")
        self.assertEqual(domain_invocation.arguments, {"radius_meters": 5000})


class AgentProfileMapperTests(unittest.TestCase):
    def test_capabilities_are_persisted_as_names(self) -> None:
        profile = AgentProfile(
            name="adoption-agent",
            system_prompt="You help adopt pets.",
            model_name="gpt-4o",
            temperature=0.7,
            capabilities=[
                ToolCapability(name="find_adoption_centers", description="Find centers"),
                ToolCapability(name="list_social_accounts", description="List socials"),
            ],
        )

        profile_model = AgentProfileMapper.to_model(profile)
        self.assertEqual(profile_model.capabilities, ["find_adoption_centers", "list_social_accounts"])
        self.assertEqual(profile_model.model_name, "gpt-4o")

        loaded = AgentProfileMapper.to_domain(profile_model)
        self.assertEqual(loaded.name, "adoption-agent")
        self.assertEqual(loaded.model_name, "gpt-4o")
        self.assertEqual([c.name for c in loaded.capabilities], [
            "find_adoption_centers",
            "list_social_accounts",
        ])


class SocialAdoptionAccountMapperTests(unittest.TestCase):
    def test_species_focus_round_trip(self) -> None:
        account = SocialAdoptionAccount(
            id=1,
            platform=SocialPlatform.INSTAGRAM,
            handle="@patitas",
            display_name="Patitas",
            profile_url="https://instagram.com/patitas",
            zone="CDMX",
            species_focus=[Species.CAT],
            is_verified=True,
            is_active=True,
        )

        account_model = SocialAdoptionAccountMapper.to_model(account)
        self.assertEqual(account_model.species_focus, ["CAT"])
        self.assertEqual(account_model.zone, "CDMX")

        loaded = SocialAdoptionAccountMapper.to_domain(account_model)
        self.assertEqual(loaded.species_focus, [Species.CAT])
        self.assertEqual(loaded.platform, SocialPlatform.INSTAGRAM)


class CareGuidelineMapperTests(unittest.TestCase):
    def test_round_trip(self) -> None:
        guideline = CareGuideline(
            id="g-1",
            species=Species.CAT,
            topic="Apartment living",
            content="Cats adapt well to apartments.",
            source="AAHA",
        )

        guideline_model = CareGuidelineMapper.to_model(guideline)
        self.assertEqual(guideline_model.species, "CAT")

        loaded = CareGuidelineMapper.to_domain(guideline_model)
        self.assertEqual(loaded, guideline)


if __name__ == "__main__":
    unittest.main()
