"""HTTP translation of domain failures.

Errors raised before the SSE stream opens become proper HTTP status codes;
errors after the stream starts are emitted as ``event: error`` frames by the
orchestrator and the route generator.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.domain.exceptions import (
    AdoptionCenterProviderError,
    AgentProfileNotFoundError,
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    LLMProviderError,
)

logger = logging.getLogger(__name__)


def _json_error(status_code: int, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"detail": detail})


async def _conversation_not_found(
    request: Request, exc: Exception
) -> JSONResponse:
    return _json_error(404, str(exc))


async def _conversation_access_denied(
    request: Request, exc: Exception
) -> JSONResponse:
    logger.warning("Rejected cross-user conversation access: %s", exc)
    return _json_error(403, str(exc))


async def _agent_profile_not_found(
    request: Request, exc: Exception
) -> JSONResponse:
    return _json_error(404, str(exc))


async def _llm_provider_error(request: Request, exc: Exception) -> JSONResponse:
    logger.error("LLM provider failure: %s", exc)
    return _json_error(502, str(exc))


async def _adoption_center_provider_error(
    request: Request, exc: Exception
) -> JSONResponse:
    logger.error("Adoption center provider failure: %s", exc)
    return _json_error(502, str(exc))


def register_exception_handlers(app: FastAPI) -> None:
    """Attach the domain-to-HTTP translations to the application."""
    app.add_exception_handler(ConversationNotFoundError, _conversation_not_found)
    app.add_exception_handler(
        ConversationAccessDeniedError, _conversation_access_denied
    )
    app.add_exception_handler(AgentProfileNotFoundError, _agent_profile_not_found)
    app.add_exception_handler(LLMProviderError, _llm_provider_error)
    app.add_exception_handler(
        AdoptionCenterProviderError, _adoption_center_provider_error
    )
