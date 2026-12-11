"""Domain exceptions shared by the application layer and the adapters."""

from __future__ import annotations


class DomainError(Exception):
    """Base class for every error raised by the domain."""


class ConversationNotFoundError(DomainError):
    """The requested conversation does not exist."""

    def __init__(self, conversation_id: int) -> None:
        self.conversation_id = conversation_id
        super().__init__(f"Conversation {conversation_id} was not found.")


class ConversationAccessDeniedError(DomainError):
    """The conversation exists but belongs to another user."""

    def __init__(self, conversation_id: int, user_id: int) -> None:
        self.conversation_id = conversation_id
        self.user_id = user_id
        super().__init__(
            f"Conversation {conversation_id} does not belong to user {user_id}."
        )


class AgentProfileNotFoundError(DomainError):
    """The agent profile referenced by a conversation does not exist."""

    def __init__(self, profile_id: int | str) -> None:
        self.profile_id = profile_id
        if isinstance(profile_id, str):
            super().__init__(f"Agent profile '{profile_id}' was not found.")
        else:
            super().__init__(f"Agent profile {profile_id} was not found.")


class LLMProviderError(DomainError):
    """The LLM provider failed (timeout, rate limit, interrupted stream, ...)."""


class VeterinaryProviderError(DomainError):
    """The external veterinary provider (e.g. Google Places) failed."""


class LocationProviderError(DomainError):
    """The external location provider failed to resolve coordinates."""


class SocialSearchProviderError(DomainError):
    """The external social-account search provider failed."""


class PetCareSearchProviderError(DomainError):
    """The external pet-care search provider failed."""


class InvalidToolArgumentsError(DomainError):
    """The model produced tool arguments that do not satisfy the tool contract."""


class ToolExecutionError(DomainError):
    """A tool handler failed while executing."""
