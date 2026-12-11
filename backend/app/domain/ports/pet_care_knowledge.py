"""Port for retrieving pet care knowledge (e.g. a RAG adapter over a curated corpus)."""

from typing import Protocol

from ..adoption.care_guideline import CareGuideline
from ..adoption.context import HouseholdProfile
from ..enums import Species


class PetCareKnowledgePort(Protocol):
    """Outbound port for searching pet care guidelines."""

    async def search_guidelines(
        self,
        query: str,
        species: Species | None,
        household: HouseholdProfile | None,
    ) -> list[CareGuideline]:
        """Return guidelines relevant to ``query``, optionally filtered by species and home."""
        ...

    async def save_guidelines(self, guidelines: list[CareGuideline]) -> None:
        """Persist discovered guidelines for future queries."""
        ...
