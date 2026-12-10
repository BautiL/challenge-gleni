"""SQLAlchemy implementation of the ``SocialAccountRepository`` port."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain import SocialAdoptionAccount
from app.domain.enums import Species
from app.domain.ports import SocialAccountRepository
from app.repositories.mappers import SocialAdoptionAccountMapper
from app.repositories.models import SocialAdoptionAccountModel


class SqlAlchemySocialAccountRepository:
    """Concrete social adoption account repository backed by PostgreSQL (async SQLAlchemy)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find_by_zone_and_species(
        self, zone: str | None, species: Species | None
    ) -> list[SocialAdoptionAccount]:
        """Return active social accounts, optionally filtered by zone and species."""
        statement = (
            select(SocialAdoptionAccountModel).where(SocialAdoptionAccountModel.is_active.is_(True))
        )
        if zone is not None:
            statement = statement.where(SocialAdoptionAccountModel.zone == zone)
        result = await self.session.execute(statement)
        accounts = [
            SocialAdoptionAccountMapper.to_domain(account_model)
            for account_model in result.scalars().all()
        ]
        if species is None:
            return accounts
        return [account for account in accounts if species in account.species_focus]
