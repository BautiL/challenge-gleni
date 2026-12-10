"""Unit of Work port: transaction boundary owned by the application layer."""

from typing import Protocol

from .agent_profile_repository import AgentProfileRepository
from .conversation_repository import ConversationRepository


class UnitOfWork(Protocol):
    """Groups the repositories that participate in one transactional scope.

    Repositories only ``add``/``flush``; ``commit`` and ``rollback`` are the
    exclusive responsibility of the application layer through this port.
    """

    conversations: ConversationRepository
    agent_profiles: AgentProfileRepository

    async def commit(self) -> None:
        """Commit the current transaction."""
        ...

    async def rollback(self) -> None:
        """Roll back the current transaction."""
        ...
