"""SQLAlchemy implementation of the ``PetCareKnowledgePort`` port (PostgreSQL full-text search)."""

from sqlalchemy import bindparam, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.types import Text

from app.domain import CareGuideline
from app.domain.adoption.context import HouseholdProfile
from app.domain.enums import Species
from app.domain.ports import PetCareKnowledgePort
from app.repositories.mappers import CareGuidelineMapper
from app.repositories.models import CareGuidelineModel


class SqlAlchemyCareGuidelineRepository:
    """Concrete pet care knowledge repository backed by PostgreSQL full-text search."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def search_guidelines(
        self,
        query: str,
        species: Species | None,
        household: HouseholdProfile | None,
    ) -> list[CareGuideline]:
        """Return care guidelines matching ``query`` via PostgreSQL full-text search."""
        condition = text(
            "to_tsvector('spanish', content) @@ plainto_tsquery('spanish', CAST(:care_query_text AS TEXT))"
        ).bindparams(bindparam("care_query_text", value=query, type_=Text))
        ranking = text(
            "ts_rank(to_tsvector('spanish', content), plainto_tsquery('spanish', CAST(:care_query_text AS TEXT)))"
        ).bindparams(bindparam("care_query_text", value=query, type_=Text))

        statement = select(CareGuidelineModel).where(condition).order_by(ranking)
        if species is not None:
            statement = statement.where(CareGuidelineModel.species == species.value)
        result = await self.session.execute(statement)
        return [
            CareGuidelineMapper.to_domain(guideline_model)
            for guideline_model in result.scalars().all()
        ]

    async def save_guidelines(self, guidelines: list[CareGuideline]) -> None:
        """Insert discovered guidelines without replacing existing records."""
        for guideline in guidelines:
            await self.session.merge(CareGuidelineMapper.to_model(guideline))
