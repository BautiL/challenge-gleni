"""Value objects describing the adopter's context: location and household."""

from dataclasses import dataclass

from ..enums import DwellingType


@dataclass(frozen=True)
class GeoLocation:
    """Geographic coordinates plus an optional human-readable reference."""

    latitude: float
    longitude: float
    neighborhood_or_city: str | None = None

    def __post_init__(self) -> None:
        if not -90.0 <= self.latitude <= 90.0:
            raise ValueError(f"latitude must be between -90 and 90, got {self.latitude}")
        if not -180.0 <= self.longitude <= 180.0:
            raise ValueError(f"longitude must be between -180 and 180, got {self.longitude}")


@dataclass(frozen=True)
class HouseholdProfile:
    """What the adopter's home looks like, used to tailor adoption and care advice."""

    dwelling_type: DwellingType | None = None
    has_children: bool | None = None
    has_other_pets: bool | None = None
    daily_hours_alone: int | None = None

    def __post_init__(self) -> None:
        if self.daily_hours_alone is not None and not 0 <= self.daily_hours_alone <= 24:
            raise ValueError(
                f"daily_hours_alone must be between 0 and 24, got {self.daily_hours_alone}"
            )


@dataclass(frozen=True)
class AdopterContext:
    """Everything known about the adopter that the conversation has gathered so far."""

    location: GeoLocation | None = None
    household: HouseholdProfile | None = None

    def has_coordinates(self) -> bool:
        return self.location is not None
