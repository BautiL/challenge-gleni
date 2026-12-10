"""Persistence port for the Conversation aggregate."""

from typing import Protocol

from ..conversational.conversation import Conversation


class ConversationRepository(Protocol):
    """Repository interface for conversations and their messages."""

    async def save(self, conversation: Conversation) -> None:
        """Persist a new conversation together with its messages."""

    async def update(self, conversation: Conversation) -> None:
        """Persist changes to an existing conversation (append-only for messages).

        Implementations must write generated identifiers back into the domain
        objects so the aggregate can keep being updated in later transactions.
        """

    async def find_by_id(self, conversation_id: int) -> Conversation | None:
        """Load a conversation with its messages by identifier."""

    async def find_by_user_id(self, user_id: int) -> list[Conversation]:
        """Load the conversations of a user, most recent first."""
