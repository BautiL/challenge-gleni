"""Read model describing an adoption center found through Google Maps."""

from dataclasses import dataclass

from .context import GeoLocation


@dataclass(frozen=True)
class AdoptionCenter:
    """A nearby place where pets can be adopted.

    This is a read model: it is produced by the ``AdoptionCenterFinderPort``
    adapter and never persisted by the domain itself.
    """

    external_place_id: str
    name: str
    address: str
    location: GeoLocation
    distance_km: float
    maps_url: str
    is_open_now: bool | None = None
    rating: float | None = None
    phone_number: str | None = None

    def __post_init__(self) -> None:
        if self.distance_km < 0:
            raise ValueError(f"distance_km cannot be negative, got {self.distance_km}")
        if self.rating is not None and not 0 <= self.rating <= 5:
            raise ValueError(f"rating must be between 0 and 5, got {self.rating}")
