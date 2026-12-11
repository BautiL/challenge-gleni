"""Conversation use cases: create, read and update the adopter context.

The HTTP layer delegates here so controllers never touch repositories,
SQLAlchemy sessions or business rules. Every method opens its own short-lived
unit of work from the injected factory and commits explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from app.application.services.turn_scope import UnitOfWorkFactory
from app.domain import (
    AdopterContext,
    AgentProfile,
    Conversation,
    GeoLocation,
    HouseholdProfile,
    LocationResolverPort,
    UnitOfWork,
)
from app.domain.exceptions import (
    AgentProfileNotFoundError,
    ConversationAccessDeniedError,
    ConversationNotFoundError,
)


@dataclass(frozen=True)
class AdopterContextPatch:
    """Partial update of the adopter context.

    ``None`` is a meaningful value (it clears the field), so the ``set_*``
    flags distinguish "clear" from "leave untouched".
    """

    location: GeoLocation | None = None
    household: HouseholdProfile | None = None
    set_location: bool = False
    set_household: bool = False


class ConversationService:
    """Use cases around the ``Conversation`` aggregate."""

    def __init__(
        self,
        unit_of_work_factory: UnitOfWorkFactory,
        *,
        default_agent_profile_name: str,
        location_resolver: LocationResolverPort | None = None,
    ) -> None:
        if not default_agent_profile_name.strip():
            raise ValueError("default_agent_profile_name must not be empty")
        self._unit_of_work_factory = unit_of_work_factory
        self._default_agent_profile_name = default_agent_profile_name.strip()
        self._location_resolver = location_resolver

    async def create_conversation(
        self,
        *,
        user_id: int,
        agent_profile_name: str | None = None,
        location: GeoLocation | None = None,
        household: HouseholdProfile | None = None,
    ) -> Conversation:
        """Create an active conversation for ``user_id``.

        Raises:
            AgentProfileNotFoundError: if the requested profile does not exist.
        """
        profile_name = (agent_profile_name or self._default_agent_profile_name).strip()
        async with self._unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.agent_profiles.find_by_name(profile_name)
            if profile is None or profile.id is None:
                raise AgentProfileNotFoundError(profile_name)

            conversation = Conversation(
                user_id=user_id,
                agent_profile_id=profile.id,
                adopter_context=AdopterContext(
                    location=location,
                    household=household,
                ),
            )
            await unit_of_work.conversations.save(conversation)
            await unit_of_work.commit()
            return conversation

    async def get_conversation(
        self, conversation_id: int, *, user_id: int
    ) -> Conversation:
        """Load a conversation after checking that it belongs to ``user_id``.

        Raises:
            ConversationNotFoundError: if it does not exist.
            ConversationAccessDeniedError: if it belongs to another user.
        """
        async with self._unit_of_work_factory() as unit_of_work:
            conversation = await self._load_owned(unit_of_work, conversation_id, user_id)
            return conversation

    async def update_context(
        self,
        conversation_id: int,
        *,
        user_id: int,
        patch: AdopterContextPatch,
    ) -> Conversation:
        """Apply a partial adopter-context update and persist it.

        Raises:
            ConversationNotFoundError: if it does not exist.
            ConversationAccessDeniedError: if it belongs to another user.
        """
        if not patch.set_location and not patch.set_household:
            raise ValueError("The context patch does not contain any field to update")

        location = patch.location
        if (
            patch.set_location
            and location is not None
            and not (location.neighborhood_or_city or "").strip()
            and self._location_resolver is not None
        ):
            neighborhood_or_city = await self._location_resolver.resolve(location)
            location = replace(
                location,
                neighborhood_or_city=neighborhood_or_city,
            )

        async with self._unit_of_work_factory() as unit_of_work:
            conversation = await self._load_owned(unit_of_work, conversation_id, user_id)
            context = conversation.adopter_context
            if patch.set_location:
                context = replace(context, location=location)
            if patch.set_household:
                context = replace(context, household=patch.household)
                conversation.update_summary(None)
            conversation.adopter_context = context
            await unit_of_work.conversations.update(conversation)
            await unit_of_work.commit()
            return conversation

    async def get_default_agent_profile(self) -> AgentProfile:
        """Return the configured default agent profile.

        Raises:
            AgentProfileNotFoundError: if the profile is not provisioned.
        """
        async with self._unit_of_work_factory() as unit_of_work:
            profile = await unit_of_work.agent_profiles.find_by_name(
                self._default_agent_profile_name
            )
            if profile is None:
                raise AgentProfileNotFoundError(self._default_agent_profile_name)
            return profile

    @staticmethod
    async def _load_owned(
        unit_of_work: UnitOfWork, conversation_id: int, user_id: int
    ) -> Conversation:
        conversation = await unit_of_work.conversations.find_by_id(conversation_id)
        if conversation is None:
            raise ConversationNotFoundError(conversation_id)
        if conversation.user_id != user_id:
            raise ConversationAccessDeniedError(conversation_id, user_id)
        return conversation
