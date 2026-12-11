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
    LLMResponseSchema,
    LLMStreamEvent,
    LLMTextDelta,
    LLMToolCall,
    Message,
    Role,
    TokenUsage,
    ToolCapability,
)
from app.domain.exceptions import LLMProviderError
from app.application.services.response_schemas import (
    ConversationSummary,
    FinalAnswer,
)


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
        response_schema: LLMResponseSchema | None = None,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Stream assistant deltas and finish with ``LLMStreamCompleted``."""
        model_kwargs: dict[str, Any] = {
            "model": profile.model_name,
            "temperature": profile.temperature,
            "api_key": self._api_key,
            "timeout": self._timeout_seconds,
            "max_retries": self._max_retries,
            "streaming": True,
            "stream_usage": True,
        }
        if response_schema is not None:
            model_kwargs["model_kwargs"] = {
                "response_format": {
                    "type": "json_schema",
                    "json_schema": {
                        "name": response_schema.name,
                        "strict": True,
                        "schema": response_schema.schema,
                    },
                }
            }
        model = ChatOpenAI(
            **model_kwargs,
        )
        runnable = (
            model.bind_tools(_to_tool_specs(tools), strict=True) if tools else model
        )
        langchain_messages = _to_langchain_messages(messages)

        accumulated: Any = None
        try:
            async for chunk in runnable.astream(langchain_messages):
                text = chunk.content
                accumulated = chunk if accumulated is None else accumulated + chunk
        except Exception as exc:
            raise LLMProviderError(f"OpenAI stream failed: {exc}") from exc

        completed = _to_completed(accumulated)
        if response_schema is not None and completed.tool_calls:
            yield completed
            return
        if response_schema is None:
            if accumulated is not None:
                text = accumulated.content
                if isinstance(text, str) and text:
                    yield LLMTextDelta(text=text)
            yield completed
            return

        structured_output = _validate_structured_output(
            accumulated, response_schema
        )
        text = (
            structured_output["answer"]
            if response_schema.name == "final_answer"
            else structured_output["summary"]
        )
        yield LLMTextDelta(text=text)
        yield LLMStreamCompleted(
            token_usage=completed.token_usage,
            finish_reason=completed.finish_reason,
            structured_output=structured_output,
        )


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


def _validate_structured_output(
    message: Any, response_schema: LLMResponseSchema
) -> dict[str, Any]:
    content = getattr(message, "content", None)
    if not isinstance(content, str):
        raise LLMProviderError("The model did not return a structured response.")
    try:
        raw_output = json.loads(content)
    except json.JSONDecodeError as exc:
        raise LLMProviderError(
            "The model returned invalid JSON for the structured response."
        ) from exc

    try:
        if response_schema.name == "final_answer":
            validated = FinalAnswer.model_validate(raw_output)
        elif response_schema.name == "conversation_summary":
            validated = ConversationSummary.model_validate(raw_output)
        else:
            raise LLMProviderError(
                f"Unsupported structured response schema: {response_schema.name}"
            )
    except ValueError as exc:
        raise LLMProviderError(
            f"The model response failed schema validation: {exc}"
        ) from exc
    return validated.model_dump(mode="json")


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
