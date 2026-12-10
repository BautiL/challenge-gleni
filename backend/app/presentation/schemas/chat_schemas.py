"""Pydantic v2 DTOs for the conversation HTTP API."""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.domain import (
    AdopterContext,
    Conversation,
    ConversationStatus,
    DwellingType,
    GeoLocation,
    HouseholdProfile,
    Message,
    Role,
    TokenUsage,
    ToolInvocation,
    ToolInvocationStatus,
)

_NonEmptyText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)
]
_ProfileName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
]


class GeoLocationDTO(BaseModel):
    """Coordinates plus an optional human-readable reference."""

    model_config = ConfigDict(extra="forbid")

    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    neighborhood_or_city: str | None = Field(default=None, max_length=255)

    def to_domain(self) -> GeoLocation:
        return GeoLocation(
            latitude=self.latitude,
            longitude=self.longitude,
            neighborhood_or_city=self.neighborhood_or_city,
        )

    @classmethod
    def from_domain(cls, location: GeoLocation) -> GeoLocationDTO:
        return cls(
            latitude=location.latitude,
            longitude=location.longitude,
            neighborhood_or_city=location.neighborhood_or_city,
        )


class HouseholdProfileDTO(BaseModel):
    """What the adopter's home looks like."""

    model_config = ConfigDict(extra="forbid")

    dwelling_type: DwellingType | None = None
    has_children: bool | None = None
    has_other_pets: bool | None = None
    daily_hours_alone: int | None = Field(default=None, ge=0, le=24)

    def to_domain(self) -> HouseholdProfile:
        return HouseholdProfile(
            dwelling_type=self.dwelling_type,
            has_children=self.has_children,
            has_other_pets=self.has_other_pets,
            daily_hours_alone=self.daily_hours_alone,
        )

    @classmethod
    def from_domain(cls, profile: HouseholdProfile) -> HouseholdProfileDTO:
        return cls(
            dwelling_type=profile.dwelling_type,
            has_children=profile.has_children,
            has_other_pets=profile.has_other_pets,
            daily_hours_alone=profile.daily_hours_alone,
        )


class AdopterContextDTO(BaseModel):
    """Everything the conversation knows about the adopter."""

    location: GeoLocationDTO | None = None
    household: HouseholdProfileDTO | None = None

    @classmethod
    def from_domain(cls, context: AdopterContext) -> AdopterContextDTO:
        return cls(
            location=(
                GeoLocationDTO.from_domain(context.location)
                if context.location is not None
                else None
            ),
            household=(
                HouseholdProfileDTO.from_domain(context.household)
                if context.household is not None
                else None
            ),
        )


class TokenUsageDTO(BaseModel):
    """Token accounting returned with a completed assistant message."""

    prompt_tokens: int = Field(ge=0)
    completion_tokens: int = Field(ge=0)
    total_tokens: int = Field(ge=0)
    estimated_cost: str

    @classmethod
    def from_domain(cls, usage: TokenUsage) -> TokenUsageDTO:
        return cls(
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            total_tokens=usage.total_tokens(),
            estimated_cost=str(usage.estimated_cost),
        )


class ToolInvocationDTO(BaseModel):
    """One tool call performed by the assistant."""

    id: int | None = None
    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]
    status: ToolInvocationStatus
    output: dict[str, Any] | None = None
    latency_ms: int | None = None

    @classmethod
    def from_domain(cls, invocation: ToolInvocation) -> ToolInvocationDTO:
        return cls(
            id=invocation.id,
            tool_call_id=invocation.tool_call_id,
            tool_name=invocation.tool_name,
            arguments=dict(invocation.arguments),
            status=invocation.status,
            output=(
                dict(invocation.output_payload)
                if invocation.output_payload is not None
                else None
            ),
            latency_ms=invocation.latency_ms,
        )


class MessageDTO(BaseModel):
    """A persisted conversation message."""

    id: int | None = None
    sequence_number: int
    role: Role
    content: str | None = None
    tool_call_id: str | None = None
    token_usage: TokenUsageDTO | None = None
    tool_invocations: list[ToolInvocationDTO] = Field(default_factory=list)
    created_at: datetime

    @classmethod
    def from_domain(cls, message: Message) -> MessageDTO:
        return cls(
            id=message.id,
            sequence_number=message.sequence_number,
            role=message.role,
            content=message.content,
            tool_call_id=message.tool_call_id,
            token_usage=(
                TokenUsageDTO.from_domain(message.token_usage)
                if message.token_usage is not None
                else None
            ),
            tool_invocations=[
                ToolInvocationDTO.from_domain(invocation)
                for invocation in message.tool_invocations
            ],
            created_at=message.created_at,
        )


class ConversationResponse(BaseModel):
    """Conversation metadata plus its ordered message history."""

    id: int
    user_id: int
    agent_profile_id: int
    status: ConversationStatus
    rolling_summary: str | None = None
    adopter_context: AdopterContextDTO
    messages: list[MessageDTO] = Field(default_factory=list)

    @classmethod
    def from_domain(cls, conversation: Conversation) -> ConversationResponse:
        if conversation.id is None:
            raise ValueError("A persisted conversation must have an identifier")
        return cls(
            id=conversation.id,
            user_id=conversation.user_id,
            agent_profile_id=conversation.agent_profile_id,
            status=conversation.status,
            rolling_summary=conversation.rolling_summary,
            adopter_context=AdopterContextDTO.from_domain(conversation.adopter_context),
            messages=[
                MessageDTO.from_domain(message) for message in conversation.messages
            ],
        )


class CreateConversationRequest(BaseModel):
    """Payload for ``POST /api/v1/conversations``."""

    model_config = ConfigDict(extra="forbid")

    agent_profile_name: _ProfileName | None = None
    location: GeoLocationDTO | None = None
    household: HouseholdProfileDTO | None = None


class SendMessageRequest(BaseModel):
    """Payload for ``POST /api/v1/conversations/{id}/messages``.

    ``location`` and ``household`` update the adopter context in the same turn
    before the model is invoked.
    """

    model_config = ConfigDict(extra="forbid")

    content: _NonEmptyText
    location: GeoLocationDTO | None = None
    household: HouseholdProfileDTO | None = None


class UpdateContextRequest(BaseModel):
    """Payload for ``PATCH /api/v1/conversations/{id}/context``.

    A present ``null`` clears the field; an omitted field is left untouched.
    At least one field must be present.
    """

    model_config = ConfigDict(extra="forbid")

    location: GeoLocationDTO | None = None
    household: HouseholdProfileDTO | None = None

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> UpdateContextRequest:
        if not self.model_fields_set:
            raise ValueError(
                "At least one of 'location' or 'household' must be provided."
            )
        return self
