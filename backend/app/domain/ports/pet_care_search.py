"""Port for finding pet care guidance on public web sources."""

from typing import Protocol

from ..adoption.care_guideline import CareGuideline
from ..enums import Species


class PetCareSearchPort(Protocol):
    """Outbound port for discovering care guidelines."""

    async def search_guidelines(
        self, query: str, species: Species | None, limit: int
    ) -> list[CareGuideline]:
        """Return public, sourced care guidelines relevant to the query."""
        ...
