"""Port for querying curated social accounts that publish adoption listings."""

from typing import Protocol

from ..adoption.social_adoption_account import SocialAdoptionAccount
from ..enums import Species


class SocialAccountRepository(Protocol):
    """Outbound port for retrieving social adoption accounts by zone and species."""

    async def find_by_zone_and_species(
        self, zone: str | None, species: Species | None
    ) -> list[SocialAdoptionAccount]:
        """Return active accounts matching the filters; ``None`` means "any"."""
        ...
