"""Conversation HTTP API: REST resources plus the SSE chat stream."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import StreamingResponse

from app.application.services.agent_orchestrator import AgentOrchestrator
from app.application.services.conversation_service import (
    AdopterContextPatch,
    ConversationService,
)
from app.core.dependencies import (
    get_agent_orchestrator,
    get_conversation_service,
    get_current_user_id,
)
from app.domain.exceptions import (
    AdoptionCenterProviderError,
    AgentProfileNotFoundError,
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    DomainError,
    LLMProviderError,
)
from app.presentation.schemas.chat_schemas import (
    ConversationResponse,
    CreateConversationRequest,
    SendMessageRequest,
    UpdateContextRequest,
)
from app.presentation.sse import format_sse, is_terminal_event, serialize_agent_event

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/conversations", tags=["conversations"])

_SSE_HEADERS = {
    "Cache-Control": "no-cache",
    "Connection": "keep-alive",
    "X-Accel-Buffering": "no",
}


@router.post(
    "",
    response_model=ConversationResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a conversation",
)
async def create_conversation(
    payload: CreateConversationRequest,
    user_id: Annotated[int, Depends(get_current_user_id)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    conversation = await service.create_conversation(
        user_id=user_id,
        agent_profile_name=payload.agent_profile_name,
        location=(
            payload.location.to_domain() if payload.location is not None else None
        ),
        household=(
            payload.household.to_domain() if payload.household is not None else None
        ),
    )
    return ConversationResponse.from_domain(conversation)


@router.get(
    "/{conversation_id}",
    response_model=ConversationResponse,
    summary="Get a conversation and its message history",
)
async def get_conversation(
    conversation_id: int,
    user_id: Annotated[int, Depends(get_current_user_id)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    conversation = await service.get_conversation(conversation_id, user_id=user_id)
    return ConversationResponse.from_domain(conversation)


@router.patch(
    "/{conversation_id}/context",
    response_model=ConversationResponse,
    summary="Update the adopter's location and/or household profile",
)
async def update_context(
    conversation_id: int,
    payload: UpdateContextRequest,
    user_id: Annotated[int, Depends(get_current_user_id)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
) -> ConversationResponse:
    patch = AdopterContextPatch(
        location=(
            payload.location.to_domain() if payload.location is not None else None
        ),
        household=(
            payload.household.to_domain() if payload.household is not None else None
        ),
        set_location="location" in payload.model_fields_set,
        set_household="household" in payload.model_fields_set,
    )
    conversation = await service.update_context(
        conversation_id,
        user_id=user_id,
        patch=patch,
    )
    return ConversationResponse.from_domain(conversation)


@router.post(
    "/{conversation_id}/messages",
    summary="Send a user message and stream the assistant reply as SSE",
    response_class=StreamingResponse,
)
async def send_message(
    conversation_id: int,
    payload: SendMessageRequest,
    request: Request,
    user_id: Annotated[int, Depends(get_current_user_id)],
    service: Annotated[ConversationService, Depends(get_conversation_service)],
    orchestrator: Annotated[AgentOrchestrator, Depends(get_agent_orchestrator)],
) -> StreamingResponse:
    # Verified *before* the stream opens so missing/foreign conversations are
    # proper 404/403 responses instead of an in-band SSE error.
    await service.get_conversation(conversation_id, user_id=user_id)

    events = orchestrator.handle_user_message(
        conversation_id,
        payload.content,
        user_id=user_id,
        location=(
            payload.location.to_domain() if payload.location is not None else None
        ),
        household=(
            payload.household.to_domain() if payload.household is not None else None
        ),
    )

    async def event_generator() -> AsyncIterator[str]:
        try:
            async for event in events:
                if await request.is_disconnected():
                    logger.info(
                        "Client disconnected from conversation %s", conversation_id
                    )
                    break
                yield serialize_agent_event(event)
                if is_terminal_event(event):
                    break
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except DomainError as exc:
            logger.warning(
                "Domain error while streaming conversation %s: %s",
                conversation_id,
                exc,
            )
            yield format_sse(
                "error",
                {
                    "code": _domain_error_code(exc),
                    "message": str(exc),
                    "recoverable": False,
                },
            )
        except Exception:
            logger.exception(
                "Unexpected failure while streaming conversation %s", conversation_id
            )
            yield format_sse(
                "error",
                {
                    "code": "INTERNAL_ERROR",
                    "message": "Ocurrió un error inesperado al procesar el mensaje.",
                    "recoverable": False,
                },
            )
        finally:
            await events.aclose()

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers=_SSE_HEADERS,
    )


def _domain_error_code(exc: DomainError) -> str:
    if isinstance(exc, ConversationNotFoundError):
        return "CONVERSATION_NOT_FOUND"
    if isinstance(exc, ConversationAccessDeniedError):
        return "ACCESS_DENIED"
    if isinstance(exc, AgentProfileNotFoundError):
        return "AGENT_PROFILE_NOT_FOUND"
    if isinstance(exc, LLMProviderError):
        return "LLM_PROVIDER_ERROR"
    if isinstance(exc, AdoptionCenterProviderError):
        return "TOOL_EXECUTION_ERROR"
    return "DOMAIN_ERROR"
