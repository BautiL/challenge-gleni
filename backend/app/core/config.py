"""Application settings loaded from environment variables / ``.env`` file."""

import json
from typing import Annotated

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic_settings.sources import NoDecode

_LOCAL_ENVIRONMENTS = frozenset({"local", "dev", "development", "test"})


class Settings(BaseSettings):
    """Runtime configuration for the pet adoption chatbot backend."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    environment: str = "local"

    # PostgreSQL (Supabase). Supabase exposes a transaction pooler (PgBouncer) on port 6543.
    # Both DATABASE_URL and the Supabase-style SUPABASE_DB_URL are accepted.
    database_url: str = Field(
        default="postgresql+asyncpg://postgres:postgres@localhost:5432/postgres",
        validation_alias=AliasChoices("DATABASE_URL", "SUPABASE_DB_URL"),
    )

    database_echo: bool = False

    # OpenAI / LangChain adapter.
    openai_api_key: str = ""
    openai_timeout_seconds: float = Field(default=60.0, gt=0)
    openai_max_retries: int = Field(default=2, ge=0)

    # Google Places (adoption-center finder).
    google_maps_api_key: str = ""
    google_maps_timeout_seconds: float = Field(default=10.0, gt=0)
    google_maps_language_code: str = "es"

    # Tavily public web search for social adoption accounts.
    tavily_api_key: str = ""
    tavily_timeout_seconds: float = Field(default=10.0, gt=0)

    # Shared retry policy for external HTTP APIs.
    external_api_max_retries: int = Field(default=2, ge=0)

    # Agent orchestration.
    agent_max_iterations: int = Field(default=5, ge=1)
    history_max_messages: int = Field(default=20, ge=1)
    default_agent_profile_name: str = "adoption-agent"

    # Development shortcut until authentication exists: requests without an
    # X-User-Id header are attributed to this user in local environments.
    default_user_id: int = Field(default=1, ge=1)

    # CORS for the Vite development server.
    cors_allow_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
    )

    @field_validator("cors_allow_origins", mode="before")
    @classmethod
    def parse_cors_allow_origins(cls, value: object) -> object:
        """Accept JSON arrays or comma-separated origins from environment variables."""
        if not isinstance(value, str):
            return value

        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            parsed = value.split(",")

        if not isinstance(parsed, list) or not all(
            isinstance(origin, str) for origin in parsed
        ):
            raise ValueError("CORS_ALLOW_ORIGINS must be a JSON list or comma-separated string")

        origins = [origin.strip() for origin in parsed if origin.strip()]
        if not origins:
            raise ValueError("CORS_ALLOW_ORIGINS must contain at least one origin")
        return origins

    @property
    def is_local_environment(self) -> bool:
        """Whether development shortcuts (such as the default user) are enabled."""
        return self.environment.strip().lower() in _LOCAL_ENVIRONMENTS


settings = Settings()
