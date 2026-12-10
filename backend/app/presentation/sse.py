"""SSE wire formatting for service-layer agent events.

The controller only translates events to text; it never decides what to emit.
The wire contract is ``event: <type>\\ndata: <json>\\n\\n``.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from enum import Enum
from typing import Any

from app.application.services.events import (
    AgentEvent,
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from app.presentation.schemas.chat_schemas import TokenUsageDTO


def format_sse(event: str, payload: Mapping[str, Any]) -> str:
    """Serialize one SSE frame, escaping the JSON payload onto a single line."""
    data = json.dumps(
        payload,
        ensure_ascii=False,
        default=_json_default,
        separators=(",", ":"),
    )
    return f"event: {event}\ndata: {data}\n\n"


def serialize_agent_event(event: AgentEvent) -> str:
    """Translate a service event into its SSE representation."""
    if isinstance(event, TokenEvent):
        return format_sse("token", {"text": event.text})
    if isinstance(event, ToolCallEvent):
        return format_sse(
            "tool_call",
            {
                "tool_call_id": event.tool_call_id,
                "tool_name": event.tool_name,
                "arguments": event.arguments,
            },
        )
    if isinstance(event, ToolResultEvent):
        return format_sse(
            "tool_result",
            {
                "tool_call_id": event.tool_call_id,
                "tool_name": event.tool_name,
                "status": event.status.value,
                "output": event.output,
                "latency_ms": event.latency_ms,
            },
        )
    if isinstance(event, DoneEvent):
        usage = (
            TokenUsageDTO.from_domain(event.token_usage).model_dump(mode="json")
            if event.token_usage is not None
            else None
        )
        return format_sse(
            "done",
            {
                "conversation_id": event.conversation_id,
                "message_id": event.message_id,
                "usage": usage,
            },
        )
    if isinstance(event, ErrorEvent):
        return format_sse(
            "error",
            {
                "code": event.code,
                "message": event.message,
                "recoverable": event.recoverable,
            },
        )
    raise TypeError(f"Unsupported agent event: {type(event).__name__}")


def is_terminal_event(event: AgentEvent) -> bool:
    """``done`` and ``error`` close the stream."""
    return isinstance(event, (DoneEvent, ErrorEvent))


def _json_default(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")
