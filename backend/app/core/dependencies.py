"""Composition root: the only module that instantiates concrete adapters.

FastAPI closes ``yield`` dependencies *before* a ``StreamingResponse`` body is
consumed, so the chat endpoint cannot depend on an already-open session. This
module therefore exposes factories (``UnitOfWorkFactory`` and
``TurnScopeFactory``) that open and close their own session inside the stream.

The older framework-agnostic helpers (``get_async_session``,
``get_unit_of_work``) remain available for scripts and non-streaming callers.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache
from typing import Annotated

from fastapi import Depends, Header, HTTPException
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.application.services.agent_orchestrator import AgentOrchestrator
from app.application.services.conversation_service import ConversationService
from app.application.services.history import HistoryPolicy
from app.application.services.turn_scope import (
    TurnScope,
    TurnScopeFactory,
    UnitOfWorkFactory,
)
from app.core.config import settings
from app.core.database import async_session_factory, database_engine
from app.domain import (
    LLMPort,
    LocationResolverPort,
    SocialAccountSearchPort,
    Scope,
    ToolExecutorPort,
    UnitOfWork,
    VeterinaryClinicFinderPort,
)
from app.infrastructure.ai.langchain_openai_adapter import LangChainOpenAIAdapter
from app.infrastructure.ai.tool_executor import PetAdoptionToolExecutor
from app.infrastructure.maps.google_geocoding_adapter import GoogleGeocodingAdapter
from app.infrastructure.maps.google_maps_places_adapter import GoogleMapsPlacesAdapter
from app.infrastructure.search import (
    TavilyPetCareSearchAdapter,
    TavilySocialAccountSearchAdapter,
)
from app.repositories.care_guidelines import SqlAlchemyCareGuidelineRepository
from app.repositories.social_adoption_accounts import SqlAlchemySocialAccountRepository
from app.repositories.unit_of_work import SqlAlchemyUnitOfWork


# --------------------------------------------------------------------------- #
# Database singletons
# --------------------------------------------------------------------------- #
def get_database_engine() -> AsyncEngine:
    """Return the application-wide async engine."""
    return database_engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Return the application-wide async session factory."""
    return async_session_factory


@asynccontextmanager
async def _open_unit_of_work() -> AsyncIterator[UnitOfWork]:
    """Open a session, yield its unit of work and close the session on exit."""
    async with async_session_factory() as session:
        yield SqlAlchemyUnitOfWork(session)


def get_unit_of_work_factory() -> UnitOfWorkFactory:
    """FastAPI dependency returning a lazy unit-of-work factory."""
    return _open_unit_of_work


# --------------------------------------------------------------------------- #
# Outbound adapters
# --------------------------------------------------------------------------- #
@lru_cache(maxsize=1)
def get_llm_port() -> LLMPort:
    """Build the LangChain/OpenAI adapter from settings.

    A missing API key is a configuration error detected before the SSE stream
    opens, so it becomes an HTTP 503 instead of a 200 with an in-band error.
    """
    if not settings.openai_api_key.strip():
        raise HTTPException(
            status_code=503,
            detail="OPENAI_API_KEY is not configured.",
        )
    return LangChainOpenAIAdapter(
        api_key=settings.openai_api_key,
        timeout_seconds=settings.openai_timeout_seconds,
        max_retries=settings.openai_max_retries,
    )


@lru_cache(maxsize=1)
def get_veterinary_clinic_finder() -> VeterinaryClinicFinderPort | None:
    """Build the Google Places veterinarian finder when an API key is configured."""
    if not settings.google_maps_api_key.strip():
        return None
    return GoogleMapsPlacesAdapter(
        api_key=settings.google_maps_api_key,
        timeout_seconds=settings.google_maps_timeout_seconds,
        language_code=settings.google_maps_language_code,
        max_retries=settings.external_api_max_retries,
    )


@lru_cache(maxsize=1)
def get_location_resolver() -> LocationResolverPort | None:
    """Build the Google reverse-geocoding adapter when configured."""
    if not settings.google_maps_api_key.strip():
        return None
    return GoogleGeocodingAdapter(
        api_key=settings.google_maps_api_key,
        timeout_seconds=settings.google_maps_timeout_seconds,
        language_code=settings.google_maps_language_code,
        max_retries=settings.external_api_max_retries,
    )


@lru_cache(maxsize=1)
def get_social_account_search() -> SocialAccountSearchPort | None:
    """Build the Tavily account search when an API key is configured."""
    if not settings.tavily_api_key.strip():
        return None
    return TavilySocialAccountSearchAdapter(
        api_key=settings.tavily_api_key,
        timeout_seconds=settings.tavily_timeout_seconds,
        max_retries=settings.external_api_max_retries,
    )


@lru_cache(maxsize=1)
def get_pet_care_search() -> TavilyPetCareSearchAdapter | None:
    """Build the public pet-care search adapter when Tavily is configured."""
    if not settings.tavily_api_key.strip():
        return None
    return TavilyPetCareSearchAdapter(
        api_key=settings.tavily_api_key,
        timeout_seconds=settings.tavily_timeout_seconds,
        max_retries=settings.external_api_max_retries,
    )


def get_user_scopes() -> tuple[Scope, ...]:
    """Return every scope until user authentication exists."""
    return tuple(Scope)


def get_tool_executor(session: AsyncSession) -> ToolExecutorPort:
    """Build the tool executor around an externally owned session."""
    return PetAdoptionToolExecutor(
        social_accounts=SqlAlchemySocialAccountRepository(session),
        social_account_search=get_social_account_search(),
        pet_care_knowledge=SqlAlchemyCareGuidelineRepository(session),
        pet_care_search=get_pet_care_search(),
        veterinary_clinic_finder=get_veterinary_clinic_finder(),
    )


async def get_async_session() -> AsyncIterator[AsyncSession]:
    """Yield a database session owned by the caller (legacy helper)."""
    async with async_session_factory() as session:
        yield session


def get_unit_of_work(session: AsyncSession) -> UnitOfWork:
    """Build the transactional boundary around ``session`` (legacy helper)."""
    return SqlAlchemyUnitOfWork(session)


# --------------------------------------------------------------------------- #
# Turn scope (unit of work + tool executor sharing one session)
# --------------------------------------------------------------------------- #
@asynccontextmanager
async def _open_turn_scope() -> AsyncIterator[TurnScope]:
    async with async_session_factory() as session:
        yield TurnScope(
            unit_of_work=SqlAlchemyUnitOfWork(session),
            tool_executor=get_tool_executor(session),
        )


def get_turn_scope_factory() -> TurnScopeFactory:
    """FastAPI dependency returning a lazy turn-scope factory."""
    return _open_turn_scope


# --------------------------------------------------------------------------- #
# Use cases
# --------------------------------------------------------------------------- #
def get_agent_orchestrator(
    turn_scope_factory: Annotated[
        TurnScopeFactory, Depends(get_turn_scope_factory)
    ],
    llm_port: Annotated[LLMPort, Depends(get_llm_port)],
) -> AgentOrchestrator:
    """Wire the orchestrator with its ports and configured limits.

    The orchestrator holds no open session: ``handle_user_message`` opens one
    from the injected factory and keeps it alive for the whole SSE stream.
    """
    return AgentOrchestrator(
        turn_scope_factory=turn_scope_factory,
        llm=llm_port,
        user_scopes=get_user_scopes(),
        max_iterations=settings.agent_max_iterations,
        history_policy=HistoryPolicy(max_messages=settings.history_max_messages),
        generate_summaries=True,
    )


def get_conversation_service(
    unit_of_work_factory: Annotated[
        UnitOfWorkFactory, Depends(get_unit_of_work_factory)
    ],
    location_resolver: Annotated[
        LocationResolverPort | None, Depends(get_location_resolver)
    ],
) -> ConversationService:
    """Wire the conversation use cases with a lazy unit of work."""
    return ConversationService(
        unit_of_work_factory,
        default_agent_profile_name=settings.default_agent_profile_name,
        location_resolver=location_resolver,
    )


# --------------------------------------------------------------------------- #
# Request identity
# --------------------------------------------------------------------------- #
def get_current_user_id(
    x_user_id: Annotated[str | None, Header(alias="X-User-Id")] = None,
) -> int:
    """Resolve the caller identity from ``X-User-Id``.

    Local environments fall back to ``settings.default_user_id`` so the API can
    be exercised without a login system; other environments require the header.
    """
    if x_user_id is None or not x_user_id.strip():
        if settings.is_local_environment:
            return settings.default_user_id
        raise HTTPException(
            status_code=401,
            detail="Missing X-User-Id header.",
        )
    try:
        user_id = int(x_user_id)
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="X-User-Id must be an integer.",
        ) from exc
    if user_id < 1:
        raise HTTPException(
            status_code=422,
            detail="X-User-Id must be a positive integer.",
        )
    return user_id
