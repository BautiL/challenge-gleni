"""SQLAlchemy implementation of the ``UnitOfWork`` port."""

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.ports import AgentProfileRepository, ConversationRepository, UnitOfWork
from app.repositories.agent_profiles import SqlAlchemyAgentProfileRepository
from app.repositories.conversations import SqlAlchemyConversationRepository


class SqlAlchemyUnitOfWork:
    """Transaction boundary backed by a request-scoped ``AsyncSession``.

    The session is owned by the caller (FastAPI dependency); this unit of work
    never closes it, only commits or rolls back the current transaction.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session
        self.conversations: ConversationRepository = SqlAlchemyConversationRepository(session)
        self.agent_profiles: AgentProfileRepository = SqlAlchemyAgentProfileRepository(session)

    async def commit(self) -> None:
        """Commit the current transaction."""
        await self._session.commit()

    async def rollback(self) -> None:
        """Roll back the current transaction."""
        await self._session.rollback()
