"""Tests for the stream-scoped ``handle_user_message`` entry point."""

from __future__ import annotations

import unittest
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.application.services.agent_orchestrator import AgentOrchestrator
from app.application.services.events import DoneEvent, ErrorEvent, TokenEvent
from app.application.services.turn_scope import TurnScope
from app.domain import (
    AgentProfile,
    Conversation,
    GeoLocation,
    HouseholdProfile,
    LLMStreamCompleted,
    LLMTextDelta,
    LLMToolCall,
    Scope,
    ToolInvocationStatus,
)
from tests.fakes import (
    FakeLLM,
    FakeToolExecutor,
    InMemoryAgentProfileRepository,
    InMemoryConversationRepository,
    InMemoryUnitOfWork,
)

_USER_ID = 7


class _TrackingScopeFactory:
    """Opens a turn scope over shared in-memory repositories."""

    def __init__(
        self,
        conversations: InMemoryConversationRepository,
        profiles: InMemoryAgentProfileRepository,
        executor: FakeToolExecutor,
    ) -> None:
        self._conversations = conversations
        self._profiles = profiles
        self._executor = executor
        self.entered = 0
        self.exited = 0
        self.unit_of_work: InMemoryUnitOfWork | None = None

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator[TurnScope]:
        self.entered += 1
        unit_of_work = InMemoryUnitOfWork(
            conversations=self._conversations,
            agent_profiles=self._profiles,
        )
        self.unit_of_work = unit_of_work
        try:
            yield TurnScope(unit_of_work=unit_of_work, tool_executor=self._executor)
        finally:
            self.exited += 1


class HandleUserMessageTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.conversations = InMemoryConversationRepository(
            [Conversation(user_id=_USER_ID, agent_profile_id=1, id=1)]
        )
        self.profiles = InMemoryAgentProfileRepository(
            [
                AgentProfile(
                    name="adoption-agent",
                    system_prompt="Eres un asistente.",
                    model_name="gpt-4o",
                )
            ]
        )
        self.executor = FakeToolExecutor()

    def _orchestrator(
        self, llm: FakeLLM
    ) -> tuple[AgentOrchestrator, _TrackingScopeFactory]:
        scope_factory = _TrackingScopeFactory(
            self.conversations, self.profiles, self.executor
        )
        orchestrator = AgentOrchestrator(
            llm=llm,
            user_scopes=tuple(Scope),
            turn_scope_factory=scope_factory,
        )
        return orchestrator, scope_factory

    async def test_scope_lives_for_the_whole_stream(self) -> None:
        orchestrator, scope_factory = self._orchestrator(
            FakeLLM([[LLMTextDelta(text="Hola"), LLMStreamCompleted()]])
        )

        events = [
            event
            async for event in orchestrator.handle_user_message(
                1, "Hola", user_id=_USER_ID
            )
        ]

        self.assertIsInstance(events[0], TokenEvent)
        self.assertIsInstance(events[-1], DoneEvent)
        self.assertEqual(scope_factory.entered, 1)
        self.assertEqual(scope_factory.exited, 1)
        assert scope_factory.unit_of_work is not None
        self.assertGreaterEqual(scope_factory.unit_of_work.commits, 2)

    async def test_ownership_denied_yields_access_error_and_no_commit(self) -> None:
        orchestrator, scope_factory = self._orchestrator(
            FakeLLM([[LLMStreamCompleted()]])
        )

        events = [
            event
            async for event in orchestrator.handle_user_message(
                1, "Hola", user_id=99
            )
        ]

        self.assertEqual(len(events), 1)
        self.assertIsInstance(events[0], ErrorEvent)
        self.assertEqual(events[0].code, "ACCESS_DENIED")
        self.assertEqual(scope_factory.exited, 1)
        assert scope_factory.unit_of_work is not None
        self.assertEqual(scope_factory.unit_of_work.commits, 0)

    async def test_missing_conversation_yields_not_found(self) -> None:
        orchestrator, _ = self._orchestrator(FakeLLM([[LLMStreamCompleted()]]))

        events = [
            event
            async for event in orchestrator.handle_user_message(
                999, "Hola", user_id=_USER_ID
            )
        ]

        self.assertIsInstance(events[0], ErrorEvent)
        self.assertEqual(events[0].code, "CONVERSATION_NOT_FOUND")

    async def test_turn_context_overrides_are_injected_into_tools(self) -> None:
        orchestrator, _ = self._orchestrator(
            FakeLLM(
                [
                    [
                        LLMStreamCompleted(
                            tool_calls=(
                                LLMToolCall(
                                    tool_call_id="call_1",
                                    tool_name="find_veterinarians",
                                    arguments={},
                                ),
                            )
                        )
                    ],
                    [LLMTextDelta(text="Listo"), LLMStreamCompleted()],
                ]
            )
        )
        location = GeoLocation(latitude=19.43, longitude=-99.13)
        household = HouseholdProfile(has_children=True, daily_hours_alone=3)

        events = [
            event
            async for event in orchestrator.handle_user_message(
                1,
                "Busca veterinarias",
                user_id=_USER_ID,
                location=location,
                household=household,
            )
        ]

        self.assertTrue(any(isinstance(event, DoneEvent) for event in events))
        self.assertEqual(self.executor.contexts[0].location, location)
        self.assertEqual(self.executor.contexts[0].household, household)
        conversation = await self.conversations.find_by_id(1)
        assert conversation is not None
        self.assertEqual(conversation.adopter_context.location, location)
        self.assertEqual(conversation.adopter_context.household, household)
        tool_invocations = [
            invocation
            for message in conversation.messages
            for invocation in message.tool_invocations
        ]
        self.assertEqual(tool_invocations[0].status, ToolInvocationStatus.EXECUTED)

    async def test_closing_the_stream_releases_the_scope(self) -> None:
        orchestrator, scope_factory = self._orchestrator(
            FakeLLM(
                [
                    [
                        LLMTextDelta(text="a"),
                        LLMTextDelta(text="b"),
                        LLMStreamCompleted(),
                    ]
                ]
            )
        )
        events = orchestrator.handle_user_message(1, "Hola", user_id=_USER_ID)

        first = await anext(events)
        self.assertIsInstance(first, TokenEvent)
        await events.aclose()

        self.assertEqual(scope_factory.exited, 1)
        assert scope_factory.unit_of_work is not None
        self.assertGreaterEqual(scope_factory.unit_of_work.rollbacks, 1)

    async def test_empty_content_yields_invalid_request(self) -> None:
        orchestrator, scope_factory = self._orchestrator(
            FakeLLM([[LLMStreamCompleted()]])
        )

        events = [
            event
            async for event in orchestrator.handle_user_message(
                1, "   ", user_id=_USER_ID
            )
        ]

        self.assertIsInstance(events[0], ErrorEvent)
        self.assertEqual(events[0].code, "INVALID_REQUEST")
        self.assertEqual(scope_factory.entered, 0)


if __name__ == "__main__":
    unittest.main()
