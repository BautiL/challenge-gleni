"""Entity representing a social media account that offers pets for adoption."""

from dataclasses import dataclass, field

from ..enums import SocialPlatform, Species


@dataclass
class SocialAdoptionAccount:
    """A curated social account publishing adoption listings for a zone and species."""

    platform: SocialPlatform
    handle: str
    display_name: str
    profile_url: str
    zone: str
    id: int | None = None
    species_focus: list[Species] = field(default_factory=list)
    is_verified: bool = False
    is_active: bool = True
