"""Persistence port for agent profiles."""

from typing import Protocol

from ..conversational.agent_profile import AgentProfile


class AgentProfileRepository(Protocol):
    """Repository interface for agent profiles."""

    async def save(self, profile: AgentProfile) -> None:
        """Persist an agent profile."""

    async def find_by_id(self, profile_id: int) -> AgentProfile | None:
        """Load an agent profile by identifier."""

    async def find_by_name(self, name: str) -> AgentProfile | None:
        """Load an agent profile by its unique name."""
