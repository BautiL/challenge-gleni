"""Service-layer events produced by the agent orchestrator.

They describe what happened during a chat turn without committing to any
transport: the controller is responsible for serializing them as SSE.
"""

from dataclasses import dataclass
from typing import Any

from app.domain import TokenUsage, ToolInvocationStatus


@dataclass(frozen=True)
class TokenEvent:
    """A chunk of assistant text."""

    text: str


@dataclass(frozen=True)
class ToolCallEvent:
    """The model requested a tool call and the executor is about to run it."""

    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class ToolResultEvent:
    """A tool call finished (successfully or not)."""

    tool_call_id: str
    tool_name: str
    status: ToolInvocationStatus
    output: dict[str, Any]
    latency_ms: int


@dataclass(frozen=True)
class DoneEvent:
    """Terminal event: the assistant turn was persisted successfully."""

    conversation_id: int
    message_id: int | None
    token_usage: TokenUsage | None


@dataclass(frozen=True)
class ErrorEvent:
    """Terminal event: the turn failed after the HTTP stream had already started."""

    code: str
    message: str
    recoverable: bool = False


AgentEvent = TokenEvent | ToolCallEvent | ToolResultEvent | DoneEvent | ErrorEvent
