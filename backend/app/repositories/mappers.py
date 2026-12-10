"""Explicit mappers between ORM models and domain entities.

Each mapper groups the ``to_domain`` / ``from_domain``-style conversions of a
single aggregate or read model, always ending in domain objects.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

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
from app.domain.enums import ConversationStatus, DwellingType, Role, Species, SocialPlatform
from app.domain.enums import ToolInvocationStatus
from app.repositories.models import (
    AgentProfileModel,
    CareGuidelineModel,
    ConversationModel,
    MessageModel,
    SocialAdoptionAccountModel,
    ToolInvocationModel,
)


class ConversationMapper:
    """Maps the ``Conversation`` aggregate to/from its ORM model."""

    @staticmethod
    def to_domain(conversation_model: ConversationModel) -> Conversation:
        """Translate a persisted conversation (with ordered messages) into a domain aggregate."""
        return Conversation(
            user_id=conversation_model.user_id,
            agent_profile_id=conversation_model.agent_profile_id,
            id=conversation_model.id,
            status=ConversationStatus(conversation_model.status),
            rolling_summary=conversation_model.rolling_summary,
            adopter_context=ConversationMapper._to_adopter_context(
                conversation_model.adopter_context
            ),
            messages=[
                MessageMapper.to_domain(message_model)
                for message_model in sorted(
                    conversation_model.messages, key=lambda message: message.sequence_number
                )
            ],
        )

    @staticmethod
    def to_model(conversation: Conversation) -> ConversationModel:
        """Translate a domain aggregate into a new ORM model ready to be persisted."""
        conversation_model = ConversationModel(
            user_id=conversation.user_id,
            agent_profile_id=conversation.agent_profile_id,
            status=conversation.status,
            rolling_summary=conversation.rolling_summary,
            adopter_context=ConversationMapper.context_to_dict(conversation.adopter_context),
        )
        # Assign (not append) so the collection is always initialized, even
        # when empty: after flush the model is persistent and reading an
        # uninitialized relationship would emit a lazy load in async code.
        conversation_model.messages = [
            MessageMapper.to_model(message) for message in conversation.messages
        ]
        return conversation_model

    @staticmethod
    def context_to_dict(context: AdopterContext | None) -> dict[str, Any] | None:
        """Serialize the adopter context into a JSONB friendly payload."""
        if context is None:
            return None
        payload: dict[str, Any] = {}
        if context.location is not None:
            payload["location"] = {
                "latitude": context.location.latitude,
                "longitude": context.location.longitude,
                "neighborhood_or_city": context.location.neighborhood_or_city,
            }
        if context.household is not None:
            payload["household"] = {
                "dwelling_type": (
                    context.household.dwelling_type.value if context.household.dwelling_type else None
                ),
                "has_children": context.household.has_children,
                "has_other_pets": context.household.has_other_pets,
                "daily_hours_alone": context.household.daily_hours_alone,
            }
        return payload or None

    @staticmethod
    def _to_adopter_context(
        payload: dict[str, Any] | None,
    ) -> AdopterContext:
        if payload is None:
            return AdopterContext()
        location_data = payload.get("location")
        household_data = payload.get("household")
        return AdopterContext(
            location=GeoLocation(**location_data) if location_data else None,
            household=(
                HouseholdProfile(
                    dwelling_type=(
                        DwellingType(household_data["dwelling_type"])
                        if household_data.get("dwelling_type")
                        else None
                    ),
                    has_children=household_data.get("has_children"),
                    has_other_pets=household_data.get("has_other_pets"),
                    daily_hours_alone=household_data.get("daily_hours_alone"),
                )
                if household_data
                else None
            ),
        )


class MessageMapper:
    """Maps a single ``Message`` to/from its ORM model."""

    @staticmethod
    def to_domain(message_model: MessageModel) -> Message:
        """Translate a persisted message into a domain message."""
        return Message(
            sequence_number=message_model.sequence_number,
            role=Role(message_model.role),
            id=message_model.id,
            content=message_model.content,
            tool_call_id=message_model.tool_call_id,
            token_usage=MessageMapper._to_token_usage(message_model),
            tool_invocations=[
                ToolInvocationMapper.to_domain(invocation_model)
                for invocation_model in message_model.tool_invocations
            ],
            created_at=message_model.created_at or datetime.now(UTC),
        )

    @staticmethod
    def to_model(message: Message) -> MessageModel:
        """Translate a domain message into a new ORM model to be attached to its conversation."""
        token_usage = message.token_usage
        message_model = MessageModel(
            sequence_number=message.sequence_number,
            role=message.role,
            content=message.content,
            tool_call_id=message.tool_call_id,
            prompt_tokens=token_usage.prompt_tokens if token_usage is not None else None,
            completion_tokens=token_usage.completion_tokens if token_usage is not None else None,
            estimated_cost=token_usage.estimated_cost if token_usage is not None else None,
            created_at=message.created_at,
        )
        # Assign (not append) so the collection is always initialized: after
        # flush, reading an uninitialized relationship in async code would
        # attempt a lazy load and raise MissingGreenlet.
        message_model.tool_invocations = [
            ToolInvocationMapper.to_model(tool_invocation)
            for tool_invocation in message.tool_invocations
        ]
        return message_model

    @staticmethod
    def apply_to_model(message: Message, message_model: MessageModel) -> None:
        """Copy the mutable fields of an existing message onto its ORM model."""
        token_usage = message.token_usage
        message_model.role = message.role
        message_model.content = message.content
        message_model.tool_call_id = message.tool_call_id
        message_model.prompt_tokens = token_usage.prompt_tokens if token_usage is not None else None
        message_model.completion_tokens = (
            token_usage.completion_tokens if token_usage is not None else None
        )
        message_model.estimated_cost = token_usage.estimated_cost if token_usage is not None else None

        invocations_by_call_id = {
            invocation_model.tool_call_id: invocation_model
            for invocation_model in message_model.tool_invocations
        }
        for tool_invocation in message.tool_invocations:
            invocation_model = invocations_by_call_id.get(tool_invocation.tool_call_id)
            if invocation_model is None:
                message_model.tool_invocations.append(
                    ToolInvocationMapper.to_model(tool_invocation)
                )
            else:
                ToolInvocationMapper.apply_to_model(tool_invocation, invocation_model)

    @staticmethod
    def _to_token_usage(message_model: MessageModel) -> TokenUsage | None:
        if (
            message_model.prompt_tokens is None
            and message_model.completion_tokens is None
            and message_model.estimated_cost is None
        ):
            return None
        return TokenUsage(
            prompt_tokens=message_model.prompt_tokens or 0,
            completion_tokens=message_model.completion_tokens or 0,
            estimated_cost=message_model.estimated_cost or Decimal("0"),
        )


class ToolInvocationMapper:
    """Maps a ``ToolInvocation`` to/from its ORM model."""

    @staticmethod
    def to_domain(tool_invocation_model: ToolInvocationModel) -> ToolInvocation:
        """Translate a persisted tool invocation into a domain tool invocation."""
        return ToolInvocation(
            id=tool_invocation_model.id,
            tool_call_id=tool_invocation_model.tool_call_id,
            tool_name=tool_invocation_model.tool_name,
            arguments=dict(tool_invocation_model.arguments) if tool_invocation_model.arguments else {},
            status=ToolInvocationStatus(tool_invocation_model.status),
            output_payload=tool_invocation_model.output_payload,
            latency_ms=tool_invocation_model.latency_ms,
        )

    @staticmethod
    def to_model(tool_invocation: ToolInvocation) -> ToolInvocationModel:
        """Translate a domain tool invocation into a new ORM model."""
        return ToolInvocationModel(
            tool_call_id=tool_invocation.tool_call_id,
            tool_name=tool_invocation.tool_name,
            arguments=dict(tool_invocation.arguments),
            status=tool_invocation.status,
            output_payload=tool_invocation.output_payload,
            latency_ms=tool_invocation.latency_ms,
        )

    @staticmethod
    def apply_to_model(
        tool_invocation: ToolInvocation, tool_invocation_model: ToolInvocationModel
    ) -> None:
        """Copy the mutable fields of an existing tool invocation onto its ORM model."""
        tool_invocation_model.tool_name = tool_invocation.tool_name
        tool_invocation_model.arguments = dict(tool_invocation.arguments)
        tool_invocation_model.status = tool_invocation.status
        tool_invocation_model.output_payload = tool_invocation.output_payload
        tool_invocation_model.latency_ms = tool_invocation.latency_ms


class AgentProfileMapper:
    """Maps the ``AgentProfile`` entity to/from its ORM model."""

    @staticmethod
    def to_domain(agent_profile_model: AgentProfileModel) -> AgentProfile:
        """Translate a persisted agent profile into a domain agent profile."""
        return AgentProfile(
            id=agent_profile_model.id,
            name=agent_profile_model.name,
            system_prompt=agent_profile_model.system_prompt,
            model_name=agent_profile_model.model_name,
            temperature=float(agent_profile_model.temperature or 0.0),
            capabilities=[
                ToolCapability(
                    name=capability,
                    description="",
                    required_scopes=frozenset(),
                    requires_user_approval=False,
                )
                for capability in (agent_profile_model.capabilities or [])
            ],
        )

    @staticmethod
    def to_model(agent_profile: AgentProfile) -> AgentProfileModel:
        """Translate a domain agent profile into a new ORM model ready to be persisted."""
        return AgentProfileModel(
            name=agent_profile.name,
            system_prompt=agent_profile.system_prompt,
            model_name=agent_profile.model_name,
            temperature=agent_profile.temperature,
            capabilities=[capability.name for capability in agent_profile.capabilities],
        )


class SocialAdoptionAccountMapper:
    """Maps the ``SocialAdoptionAccount`` entity to/from its ORM model."""

    @staticmethod
    def to_domain(social_adoption_account_model: SocialAdoptionAccountModel) -> SocialAdoptionAccount:
        """Translate a persisted social adoption account into a domain entity."""
        return SocialAdoptionAccount(
            id=social_adoption_account_model.id,
            platform=SocialPlatform(social_adoption_account_model.platform),
            handle=social_adoption_account_model.handle,
            display_name=social_adoption_account_model.display_name,
            profile_url=social_adoption_account_model.profile_url,
            zone=social_adoption_account_model.zone,
            species_focus=[
                Species(species) for species in (social_adoption_account_model.species_focus or [])
            ],
            is_verified=social_adoption_account_model.is_verified,
            is_active=social_adoption_account_model.is_active,
        )

    @staticmethod
    def to_model(social_adoption_account: SocialAdoptionAccount) -> SocialAdoptionAccountModel:
        """Translate a domain social adoption account into a new ORM model."""
        return SocialAdoptionAccountModel(
            platform=social_adoption_account.platform.value,
            handle=social_adoption_account.handle,
            display_name=social_adoption_account.display_name,
            profile_url=social_adoption_account.profile_url,
            zone=social_adoption_account.zone,
            species_focus=[species.value for species in social_adoption_account.species_focus],
            is_verified=social_adoption_account.is_verified,
            is_active=social_adoption_account.is_active,
        )


class CareGuidelineMapper:
    """Maps the ``CareGuideline`` read model to/from its ORM model."""

    @staticmethod
    def to_domain(care_guideline_model: CareGuidelineModel) -> CareGuideline:
        """Translate a persisted care guideline into a domain read model."""
        return CareGuideline(
            id=care_guideline_model.id,
            species=Species(care_guideline_model.species),
            topic=care_guideline_model.topic,
            content=care_guideline_model.content,
            source=care_guideline_model.source,
        )

    @staticmethod
    def to_model(care_guideline: CareGuideline) -> CareGuidelineModel:
        """Translate a domain care guideline into a new ORM model."""
        return CareGuidelineModel(
            id=care_guideline.id,
            species=care_guideline.species.value,
            topic=care_guideline.topic,
            content=care_guideline.content,
            source=care_guideline.source,
        )
