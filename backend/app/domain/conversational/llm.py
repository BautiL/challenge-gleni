"""Provider-agnostic streaming events produced by an ``LLMPort`` implementation.

These types deliberately know nothing about OpenAI or LangChain: the adapter
translates the provider protocol into these domain events.
"""

from dataclasses import dataclass, field
from typing import Any

from .token_usage import TokenUsage


@dataclass(frozen=True)
class LLMResponseSchema:
    """JSON Schema used to constrain a non-tool model response."""

    name: str
    schema: dict[str, Any]


@dataclass(frozen=True)
class LLMTextDelta:
    """A chunk of assistant text produced while streaming."""

    text: str


@dataclass(frozen=True)
class LLMToolCall:
    """A fully assembled tool call requested by the model."""

    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMStreamCompleted:
    """Terminal event of a model invocation, with tool calls and token usage."""

    tool_calls: tuple[LLMToolCall, ...] = ()
    token_usage: TokenUsage | None = None
    finish_reason: str | None = None
    structured_output: dict[str, Any] | None = None


LLMStreamEvent = LLMTextDelta | LLMStreamCompleted
