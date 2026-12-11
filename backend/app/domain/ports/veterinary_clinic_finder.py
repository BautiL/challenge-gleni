"""Port for finding veterinary clinics near the adopter."""

from typing import Protocol

from ..adoption.veterinary_clinic import VeterinaryClinic
from ..adoption.context import GeoLocation


class VeterinaryClinicFinderPort(Protocol):
    """Outbound port the application uses to locate nearby veterinary clinics."""

    async def find_nearby(
        self, location: GeoLocation, radius_meters: int, limit: int
    ) -> list[VeterinaryClinic]:
        """Return veterinary clinics within ``radius_meters``, nearest first."""
        ...
