"""LangChain/OpenAI adapter: the only module allowed to import LangChain.

It translates the provider protocol into the domain streaming events defined in
``app.domain.conversational.llm``. No LangChain type appears in its public
signature.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Sequence
from typing import Any

from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_openai import ChatOpenAI

from app.domain import (
    AgentProfile,
    LLMStreamCompleted,
    LLMStreamEvent,
    LLMTextDelta,
    LLMToolCall,
    Message,
    Role,
    TokenUsage,
    ToolCapability,
)
from app.domain.exceptions import LLMProviderError


class LangChainOpenAIAdapter:
    """``LLMPort`` implementation backed by ``langchain_openai.ChatOpenAI``."""

    def __init__(
        self,
        *,
        api_key: str,
        timeout_seconds: float = 60.0,
        max_retries: int = 2,
    ) -> None:
        if not api_key:
            raise ValueError("An OpenAI API key is required to build the adapter.")
        if timeout_seconds <= 0:
            raise ValueError(f"timeout_seconds must be positive, got {timeout_seconds}")
        if max_retries < 0:
            raise ValueError(f"max_retries cannot be negative, got {max_retries}")
        self._api_key = api_key
        self._timeout_seconds = timeout_seconds
        self._max_retries = max_retries

    async def stream(
        self,
        *,
        profile: AgentProfile,
        messages: Sequence[Message],
        tools: Sequence[ToolCapability],
    ) -> AsyncIterator[LLMStreamEvent]:
        """Stream assistant deltas and finish with ``LLMStreamCompleted``."""
        model = ChatOpenAI(
            model=profile.model_name,
            temperature=profile.temperature,
            api_key=self._api_key,
            timeout=self._timeout_seconds,
            max_retries=self._max_retries,
            streaming=True,
            stream_usage=True,
        )
        runnable = (
            model.bind_tools(_to_tool_specs(tools), strict=True) if tools else model
        )
        langchain_messages = _to_langchain_messages(messages)

        accumulated: Any = None
        try:
            async for chunk in runnable.astream(langchain_messages):
                text = chunk.content
                if isinstance(text, str) and text:
                    yield LLMTextDelta(text=text)
                accumulated = chunk if accumulated is None else accumulated + chunk
        except Exception as exc:
            raise LLMProviderError(f"OpenAI stream failed: {exc}") from exc

        yield _to_completed(accumulated)


def _to_tool_specs(tools: Sequence[ToolCapability]) -> list[dict[str, Any]]:
    """Convert capabilities into the OpenAI function-calling schema."""
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters_schema,
            },
        }
        for tool in tools
    ]


def _to_langchain_messages(messages: Sequence[Message]) -> list[BaseMessage]:
    """Map domain messages to LangChain messages, role by role."""
    translated: list[BaseMessage] = []
    for message in messages:
        if message.role == Role.SYSTEM:
            translated.append(SystemMessage(content=message.content or ""))
        elif message.role == Role.USER:
            translated.append(HumanMessage(content=message.content or ""))
        elif message.role == Role.ASSISTANT:
            if message.tool_invocations:
                translated.append(
                    AIMessage(
                        content=message.content or "",
                        tool_calls=[
                            {
                                "id": invocation.tool_call_id,
                                "name": invocation.tool_name,
                                "args": dict(invocation.arguments),
                                "type": "tool_call",
                            }
                            for invocation in message.tool_invocations
                        ],
                    )
                )
            else:
                translated.append(AIMessage(content=message.content or ""))
        elif message.role == Role.TOOL:
            if message.tool_call_id is None:
                raise LLMProviderError("A TOOL message is missing its tool_call_id.")
            translated.append(
                ToolMessage(
                    content=message.content or "",
                    tool_call_id=message.tool_call_id,
                )
            )
        else:
            raise LLMProviderError(f"Unsupported message role: {message.role}")
    return translated


def _to_completed(message: Any) -> LLMStreamCompleted:
    """Normalize the accumulated LangChain chunk into a domain completion event."""
    if message is None:
        return LLMStreamCompleted()

    tool_calls: list[LLMToolCall] = []
    for raw_call in getattr(message, "tool_calls", None) or []:
        tool_call_id = raw_call.get("id")
        tool_name = raw_call.get("name")
        if not tool_call_id or not tool_name:
            raise LLMProviderError("The model produced an incomplete tool call.")
        arguments = raw_call.get("args", {})
        if isinstance(arguments, str):
            try:
                arguments = json.loads(arguments)
            except json.JSONDecodeError as exc:
                raise LLMProviderError(
                    "The model produced invalid JSON tool arguments."
                ) from exc
        if not isinstance(arguments, dict):
            raise LLMProviderError(
                "The model produced tool arguments that are not a JSON object."
            )
        tool_calls.append(
            LLMToolCall(
                tool_call_id=str(tool_call_id),
                tool_name=str(tool_name),
                arguments=arguments,
            )
        )

    response_metadata = getattr(message, "response_metadata", None) or {}
    return LLMStreamCompleted(
        tool_calls=tuple(tool_calls),
        token_usage=_to_token_usage(getattr(message, "usage_metadata", None)),
        finish_reason=response_metadata.get("finish_reason"),
    )


def _to_token_usage(metadata: Any) -> TokenUsage | None:
    """Translate LangChain ``usage_metadata`` into the domain value object."""
    if not isinstance(metadata, dict):
        return None
    prompt_tokens = int(metadata.get("input_tokens") or 0)
    completion_tokens = int(metadata.get("output_tokens") or 0)
    if prompt_tokens == 0 and completion_tokens == 0:
        return None
    return TokenUsage(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )
