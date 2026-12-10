"""Enumerations shared by the conversational core and the adoption subdomain."""

from enum import StrEnum


class ConversationStatus(StrEnum):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"
    SUSPENDED = "SUSPENDED"


class Role(StrEnum):
    SYSTEM = "SYSTEM"
    USER = "USER"
    ASSISTANT = "ASSISTANT"
    TOOL = "TOOL"


class ToolInvocationStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    EXECUTED = "EXECUTED"
    FAILED = "FAILED"


class Scope(StrEnum):
    FIND_ADOPTION_CENTERS = "FIND_ADOPTION_CENTERS"
    LIST_SOCIAL_ACCOUNTS = "LIST_SOCIAL_ACCOUNTS"
    QUERY_PET_CARE = "QUERY_PET_CARE"


class Species(StrEnum):
    DOG = "DOG"
    CAT = "CAT"
    RABBIT = "RABBIT"
    BIRD = "BIRD"
    OTHER = "OTHER"


class DwellingType(StrEnum):
    SMALL_APARTMENT = "SMALL_APARTMENT"
    LARGE_APARTMENT = "LARGE_APARTMENT"
    HOUSE_NO_YARD = "HOUSE_NO_YARD"
    HOUSE_WITH_YARD = "HOUSE_WITH_YARD"


class SocialPlatform(StrEnum):
    INSTAGRAM = "INSTAGRAM"
    FACEBOOK = "FACEBOOK"
    TIKTOK = "TIKTOK"
