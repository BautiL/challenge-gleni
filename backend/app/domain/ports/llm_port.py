"""Port for streaming chat completions from an LLM provider."""

from collections.abc import AsyncIterator, Sequence
from typing import Protocol

from ..conversational.agent_profile import AgentProfile
from ..conversational.llm import LLMResponseSchema, LLMStreamEvent
from ..conversational.message import Message
from ..conversational.tools import ToolCapability


class LLMPort(Protocol):
    """Outbound port implemented by the LangChain/OpenAI adapter."""

    def stream(
        self,
        *,
        profile: AgentProfile,
        messages: Sequence[Message],
        tools: Sequence[ToolCapability],
        response_schema: LLMResponseSchema | None = None,
    ) -> AsyncIterator[LLMStreamEvent]:
        """Stream assistant text deltas and finish with ``LLMStreamCompleted``."""
        ...
