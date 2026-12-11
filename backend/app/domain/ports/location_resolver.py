"""Port for resolving geographic coordinates to a human-readable place."""

from typing import Protocol

from ..adoption.context import GeoLocation


class LocationResolverPort(Protocol):
    """Outbound port the application uses for reverse geocoding."""

    async def resolve(self, location: GeoLocation) -> str | None:
        """Return the neighborhood or locality for the coordinates."""
        ...
