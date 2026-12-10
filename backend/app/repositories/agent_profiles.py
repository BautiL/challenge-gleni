"""SQLAlchemy implementation of the ``AgentProfileRepository`` port."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import AgentProfile
from app.domain.ports import AgentProfileRepository
from app.repositories.mappers import AgentProfileMapper
from app.repositories.models import AgentProfileModel


class SqlAlchemyAgentProfileRepository:
    """Concrete agent profile repository backed by PostgreSQL (async SQLAlchemy)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, profile: AgentProfile) -> None:
        """Persist an agent profile. Transaction ownership stays in the unit of work."""
        self.session.add(AgentProfileMapper.to_model(profile))
        await self.session.flush()

    async def find_by_id(self, profile_id: int) -> AgentProfile | None:
        """Load an agent profile by identifier."""
        agent_profile_model = await self.session.get(AgentProfileModel, profile_id)
        if agent_profile_model is None:
            return None
        return AgentProfileMapper.to_domain(agent_profile_model)

    async def find_by_name(self, name: str) -> AgentProfile | None:
        """Load an agent profile by its unique name."""
        result = await self.session.execute(
            select(AgentProfileModel).where(AgentProfileModel.name == name)
        )
        agent_profile_model = result.scalar_one_or_none()
        if agent_profile_model is None:
            return None
        return AgentProfileMapper.to_domain(agent_profile_model)
