"""In-memory fakes for application-layer unit tests (no I/O)."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Any

from app.domain import (
    AgentProfile,
    Conversation,
    LLMStreamEvent,
    ToolExecutionContext,
    ToolExecutionResult,
    ToolInvocation,
)


class InMemoryConversationRepository:
    """``ConversationRepository`` fake that also simulates id write-back."""

    def __init__(self, initial: Sequence[Conversation] = ()) -> None:
        self._items: dict[int, Conversation] = {}
        self._next_conversation_id = 1
        self._next_message_id = 1
        self._next_invocation_id = 1
        for conversation in initial:
            if conversation.id is None:
                conversation.id = self._next_conversation_id
            self._next_conversation_id = max(
                self._next_conversation_id, conversation.id + 1
            )
            self._items[conversation.id] = conversation

    async def save(self, conversation: Conversation) -> None:
        if conversation.id is None:
            conversation.id = self._next_conversation_id
            self._next_conversation_id += 1
        self._items[conversation.id] = conversation

    async def update(self, conversation: Conversation) -> None:
        if conversation.id is None:
            raise ValueError("Cannot update a conversation without an identifier")
        self._assign_ids(conversation)
        self._items[conversation.id] = conversation

    async def find_by_id(self, conversation_id: int) -> Conversation | None:
        return self._items.get(conversation_id)

    async def find_by_user_id(self, user_id: int) -> list[Conversation]:
        return [
            conversation
            for conversation in self._items.values()
            if conversation.user_id == user_id
        ]

    def _assign_ids(self, conversation: Conversation) -> None:
        for message in conversation.messages:
            if message.id is None:
                message.id = self._next_message_id
                self._next_message_id += 1
            for invocation in message.tool_invocations:
                if invocation.id is None:
                    invocation.id = self._next_invocation_id
                    self._next_invocation_id += 1


class InMemoryAgentProfileRepository:
    """``AgentProfileRepository`` fake keyed by name and id."""

    def __init__(self, initial: Sequence[AgentProfile] = ()) -> None:
        self._by_name: dict[str, AgentProfile] = {}
        self._by_id: dict[int, AgentProfile] = {}
        self._next_id = 1
        for profile in initial:
            if profile.id is None:
                profile.id = self._next_id
            self._next_id = max(self._next_id, profile.id + 1)
            self._by_name[profile.name] = profile
            self._by_id[profile.id] = profile

    async def save(self, profile: AgentProfile) -> None:
        if profile.id is None:
            profile.id = self._next_id
            self._next_id += 1
        self._by_name[profile.name] = profile
        self._by_id[profile.id] = profile

    async def find_by_id(self, profile_id: int) -> AgentProfile | None:
        return self._by_id.get(profile_id)

    async def find_by_name(self, name: str) -> AgentProfile | None:
        return self._by_name.get(name)


class InMemoryUnitOfWork:
    """``UnitOfWork`` fake that counts commit/rollback calls."""

    def __init__(
        self,
        *,
        conversations: InMemoryConversationRepository | None = None,
        agent_profiles: InMemoryAgentProfileRepository | None = None,
    ) -> None:
        self.conversations = conversations or InMemoryConversationRepository()
        self.agent_profiles = agent_profiles or InMemoryAgentProfileRepository()
        self.commits = 0
        self.rollbacks = 0

    async def commit(self) -> None:
        self.commits += 1

    async def rollback(self) -> None:
        self.rollbacks += 1


class FakeLLM:
    """``LLMPort`` fake that replays one script per call.

    A script is a sequence of events; an exception instance in the script is
    raised to simulate a provider failure mid-stream.
    """

    def __init__(
        self, scripts: Sequence[Sequence[LLMStreamEvent | BaseException]]
    ) -> None:
        if not scripts:
            raise ValueError("FakeLLM needs at least one script")
        self._scripts = [list(script) for script in scripts]
        self.calls: list[dict[str, Any]] = []
        self._call_index = 0

    async def stream(
        self,
        *,
        profile: AgentProfile,
        messages: Sequence[Any],
        tools: Sequence[Any],
    ) -> AsyncIterator[LLMStreamEvent]:
        self.calls.append(
            {"profile": profile, "messages": list(messages), "tools": list(tools)}
        )
        script = self._scripts[min(self._call_index, len(self._scripts) - 1)]
        self._call_index += 1
        for event in script:
            if isinstance(event, BaseException):
                raise event
            yield event


class FakeToolExecutor:
    """``ToolExecutorPort`` fake with configurable results per tool name."""

    def __init__(
        self, results: dict[str, ToolExecutionResult] | None = None
    ) -> None:
        self._results = results or {}
        self.invocations: list[ToolInvocation] = []
        self.contexts: list[ToolExecutionContext] = []

    async def execute(
        self, invocation: ToolInvocation, context: ToolExecutionContext
    ) -> ToolExecutionResult:
        self.invocations.append(invocation)
        self.contexts.append(context)
        return self._results.get(
            invocation.tool_name,
            ToolExecutionResult(succeeded=True, output={"ok": True}, latency_ms=1),
        )


class BarrierToolExecutor:
    """Executor that only succeeds if every tool starts before any finishes."""

    def __init__(self, expected: int, timeout: float = 1.0) -> None:
        self._expected = expected
        self._timeout = timeout
        self._started = 0
        self._all_started = asyncio.Event()
        self.invocations: list[ToolInvocation] = []

    async def execute(
        self, invocation: ToolInvocation, context: ToolExecutionContext
    ) -> ToolExecutionResult:
        self.invocations.append(invocation)
        self._started += 1
        if self._started >= self._expected:
            self._all_started.set()
        await asyncio.wait_for(self._all_started.wait(), timeout=self._timeout)
        return ToolExecutionResult(succeeded=True, output={}, latency_ms=0)
