"""Port for discovering public social accounts through a search provider."""

from typing import Protocol

from ..adoption.social_adoption_account import SocialAdoptionAccount
from ..enums import Species


class SocialAccountSearchPort(Protocol):
    """Outbound port for discovering social adoption accounts on the web."""

    async def search_accounts(
        self, zone: str, species: Species | None, limit: int
    ) -> list[SocialAdoptionAccount]:
        """Return public social profile results matching the requested area."""
        ...
