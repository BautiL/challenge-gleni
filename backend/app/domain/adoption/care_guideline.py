"""Read model holding a piece of pet care knowledge."""

from dataclasses import dataclass

from ..enums import Species


@dataclass(frozen=True)
class CareGuideline:
    """A single care guideline for a species and topic.

    Produced by the ``PetCareKnowledgePort`` adapter (e.g. a RAG pipeline over
    a curated knowledge base) and consumed by the chat orchestration.
    """

    id: str
    species: Species
    topic: str
    content: str
    source: str
