"""Port for finding adoption centers near the adopter (e.g. a Google Maps adapter)."""

from typing import Protocol

from ..adoption.adoption_center import AdoptionCenter
from ..adoption.context import GeoLocation


class AdoptionCenterFinderPort(Protocol):
    """Outbound port the application uses to locate nearby adoption centers."""

    async def find_nearby(
        self, location: GeoLocation, radius_meters: int, limit: int
    ) -> list[AdoptionCenter]:
        """Return adoption centers within ``radius_meters`` of ``location``, nearest first."""
        ...
