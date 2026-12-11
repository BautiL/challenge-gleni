"""HTTP layer tests: REST endpoints, SSE framing and error mapping."""

from __future__ import annotations

import json
import unittest
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from starlette.testclient import TestClient

from app.application.services.agent_orchestrator import AgentOrchestrator
from app.application.services.conversation_service import ConversationService
from app.application.services.events import (
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from app.core.dependencies import (
    get_agent_orchestrator,
    get_conversation_service,
)
from app.domain import (
    AgentProfile,
    Conversation,
    LLMStreamCompleted,
    LLMTextDelta,
    LLMToolCall,
    Scope,
    TokenUsage,
    ToolInvocationStatus,
)
from app.domain.exceptions import LLMProviderError
from app.main import create_app
from app.presentation.sse import format_sse, serialize_agent_event
from tests.fakes import (
    FakeLLM,
    FakeToolExecutor,
    InMemoryAgentProfileRepository,
    InMemoryConversationRepository,
    InMemoryUnitOfWork,
)

_USER_ID = 7


def parse_sse(body: str) -> list[tuple[str, dict[str, object]]]:
    frames: list[tuple[str, dict[str, object]]] = []
    for frame in body.split("\n\n"):
        if not frame.strip():
            continue
        event_name = ""
        data = ""
        for line in frame.splitlines():
            if line.startswith("event: "):
                event_name = line[len("event: ") :]
            elif line.startswith("data: "):
                data = line[len("data: ") :]
        frames.append((event_name, json.loads(data)))
    return frames


class SseFormattingTests(unittest.TestCase):
    def test_token_frame(self) -> None:
        self.assertEqual(
            format_sse("token", {"text": "Hola"}),
            'event: token\ndata: {"text":"Hola"}\n\n',
        )

    def test_serializes_every_event_type(self) -> None:
        usage = TokenUsage(prompt_tokens=3, completion_tokens=2)
        cases = [
            TokenEvent(text="Hola"),
            ToolCallEvent(
                tool_call_id="call_1",
                tool_name="find_veterinarians",
                arguments={"limit": 3},
            ),
            ToolResultEvent(
                tool_call_id="call_1",
                tool_name="find_veterinarians",
                status=ToolInvocationStatus.EXECUTED,
                output={"count": 0},
                latency_ms=12,
            ),
            DoneEvent(conversation_id=1, message_id=2, token_usage=usage),
            ErrorEvent(code="LLM_PROVIDER_ERROR", message="boom"),
        ]

        frames = [parse_sse(serialize_agent_event(event)) for event in cases]

        self.assertEqual(
            [frame[0][0] for frame in frames],
            ["token", "tool_call", "tool_result", "done", "error"],
        )
        self.assertEqual(frames[0][0][1], {"text": "Hola"})
        self.assertEqual(frames[2][0][1]["status"], "EXECUTED")
        done_payload = frames[3][0][1]
        self.assertEqual(done_payload["conversation_id"], 1)
        self.assertEqual(done_payload["usage"]["total_tokens"], 5)
        self.assertEqual(
            frames[4][0][1],
            {
                "code": "LLM_PROVIDER_ERROR",
                "message": "boom",
                "recoverable": False,
            },
        )


class ChatRouterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.conversations = InMemoryConversationRepository(
            [Conversation(user_id=_USER_ID, agent_profile_id=1, id=1)]
        )
        self.profiles = InMemoryAgentProfileRepository(
            [
                AgentProfile(
                    name="adoption-agent",
                    system_prompt="Eres un asistente de adopción.",
                    model_name="gpt-4o",
                )
            ]
        )

    def _build_client(
        self, llm: FakeLLM | None = None, executor: FakeToolExecutor | None = None
    ) -> TestClient:
        orchestrator = AgentOrchestrator(
            unit_of_work=InMemoryUnitOfWork(
                conversations=self.conversations,
                agent_profiles=self.profiles,
            ),
            llm=llm
            or FakeLLM(
                [
                    [
                        LLMTextDelta(text="Hola"),
                        LLMTextDelta(text=" mundo"),
                        LLMStreamCompleted(token_usage=TokenUsage(3, 2)),
                    ]
                ]
            ),
            tool_executor=executor or FakeToolExecutor(),
            user_scopes=tuple(Scope),
        )

        @asynccontextmanager
        async def unit_of_work_factory() -> AsyncIterator[InMemoryUnitOfWork]:
            yield InMemoryUnitOfWork(
                conversations=self.conversations,
                agent_profiles=self.profiles,
            )

        service = ConversationService(
            unit_of_work_factory,
            default_agent_profile_name="adoption-agent",
        )
        app = create_app()
        app.dependency_overrides[get_agent_orchestrator] = lambda: orchestrator
        app.dependency_overrides[get_conversation_service] = lambda: service
        return TestClient(app)

    def _headers(self, user_id: int = _USER_ID) -> dict[str, str]:
        return {"X-User-Id": str(user_id)}

    def test_streams_tokens_and_done(self) -> None:
        client = self._build_client()

        response = client.post(
            "/api/v1/conversations/1/messages",
            json={"content": "Hola"},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.headers["content-type"].startswith("text/event-stream"))
        self.assertEqual(response.headers["cache-control"], "no-cache")
        self.assertEqual(response.headers["connection"], "keep-alive")
        self.assertEqual(response.headers["x-accel-buffering"], "no")
        frames = parse_sse(response.text)
        self.assertEqual(
            [event for event, _ in frames], ["token", "token", "done"]
        )
        self.assertEqual(
            "".join(payload["text"] for event, payload in frames if event == "token"),
            "Hola mundo",
        )

    def test_unknown_conversation_returns_404(self) -> None:
        client = self._build_client()

        response = client.post(
            "/api/v1/conversations/999/messages",
            json={"content": "Hola"},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 404)
        self.assertIn("999", response.json()["detail"])

    def test_foreign_conversation_returns_403(self) -> None:
        client = self._build_client()

        response = client.post(
            "/api/v1/conversations/1/messages",
            json={"content": "Hola"},
            headers=self._headers(user_id=99),
        )

        self.assertEqual(response.status_code, 403)

    def test_blank_content_returns_422(self) -> None:
        client = self._build_client()

        response = client.post(
            "/api/v1/conversations/1/messages",
            json={"content": "   "},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 422)

    def test_provider_failure_becomes_sse_error(self) -> None:
        client = self._build_client(
            llm=FakeLLM([[LLMTextDelta(text="parcial"), LLMProviderError("cortado")]])
        )

        response = client.post(
            "/api/v1/conversations/1/messages",
            json={"content": "Hola"},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 200)
        frames = parse_sse(response.text)
        self.assertEqual(frames[-1][0], "error")
        self.assertEqual(frames[-1][1]["code"], "LLM_PROVIDER_ERROR")

    def test_get_history_returns_messages(self) -> None:
        client = self._build_client()
        client.post(
            "/api/v1/conversations/1/messages",
            json={"content": "Hola"},
            headers=self._headers(),
        )

        response = client.get("/api/v1/conversations/1", headers=self._headers())

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["id"], 1)
        self.assertEqual(
            [message["role"] for message in payload["messages"]],
            ["USER", "ASSISTANT"],
        )
        self.assertEqual(payload["messages"][1]["token_usage"]["total_tokens"], 5)

    def test_create_conversation_uses_default_profile(self) -> None:
        client = self._build_client()

        response = client.post(
            "/api/v1/conversations",
            json={"household": {"has_children": True, "daily_hours_alone": 4}},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["user_id"], _USER_ID)
        self.assertEqual(payload["agent_profile_id"], 1)
        self.assertTrue(payload["adopter_context"]["household"]["has_children"])
        self.assertEqual(payload["messages"], [])

    def test_create_conversation_rejects_unknown_profile(self) -> None:
        client = self._build_client()

        response = client.post(
            "/api/v1/conversations",
            json={"agent_profile_name": "missing-profile"},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 404)

    def test_patch_context_updates_and_clears_fields(self) -> None:
        client = self._build_client()
        client.patch(
            "/api/v1/conversations/1/context",
            json={
                "location": {
                    "latitude": 19.43,
                    "longitude": -99.13,
                    "neighborhood_or_city": "CDMX",
                }
            },
            headers=self._headers(),
        )

        response = client.patch(
            "/api/v1/conversations/1/context",
            json={"location": None},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.json()["adopter_context"]["location"])

    def test_patch_context_requires_a_field(self) -> None:
        client = self._build_client()

        response = client.patch(
            "/api/v1/conversations/1/context",
            json={},
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 422)

    def test_patch_context_rejects_foreign_user(self) -> None:
        client = self._build_client()

        response = client.patch(
            "/api/v1/conversations/1/context",
            json={"location": {"latitude": 1.0, "longitude": 2.0}},
            headers=self._headers(user_id=99),
        )

        self.assertEqual(response.status_code, 403)

    def test_send_message_applies_location_for_the_turn(self) -> None:
        executor = FakeToolExecutor()
        client = self._build_client(
            llm=FakeLLM(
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
            ),
            executor=executor,
        )

        response = client.post(
            "/api/v1/conversations/1/messages",
            json={
                "content": "Busca veterinarias",
                "location": {
                    "latitude": 19.43,
                    "longitude": -99.13,
                    "neighborhood_or_city": "CDMX",
                },
            },
            headers=self._headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIsNotNone(executor.contexts[0].location)
        assert executor.contexts[0].location is not None
        self.assertEqual(executor.contexts[0].location.latitude, 19.43)


class CurrentUserDependencyTests(unittest.TestCase):
    def test_default_user_in_local_environment(self) -> None:
        from app.core.dependencies import get_current_user_id

        self.assertEqual(get_current_user_id(None), 1)

    def test_invalid_header_returns_422(self) -> None:
        from fastapi import HTTPException

        from app.core.dependencies import get_current_user_id

        with self.assertRaises(HTTPException) as context:
            get_current_user_id("not-an-int")
        self.assertEqual(context.exception.status_code, 422)

    def test_parses_a_valid_header(self) -> None:
        from app.core.dependencies import get_current_user_id

        self.assertEqual(get_current_user_id("42"), 42)

    def test_header_is_required_outside_local_environments(self) -> None:
        from fastapi import HTTPException

        from app.core import dependencies
        from app.core.config import settings

        original = settings.environment
        settings.environment = "production"
        try:
            with self.assertRaises(HTTPException) as context:
                dependencies.get_current_user_id(None)
            self.assertEqual(context.exception.status_code, 401)
        finally:
            settings.environment = original


class CompositionRootTests(unittest.TestCase):
    def test_missing_openai_key_is_a_503(self) -> None:
        from fastapi import HTTPException

        from app.core import dependencies
        from app.core.config import settings

        original = settings.openai_api_key
        settings.openai_api_key = ""
        dependencies.get_llm_port.cache_clear()
        try:
            with self.assertRaises(HTTPException) as context:
                dependencies.get_llm_port()
            self.assertEqual(context.exception.status_code, 503)
        finally:
            settings.openai_api_key = original
            dependencies.get_llm_port.cache_clear()

    def test_maps_finder_is_optional(self) -> None:
        from app.core import dependencies
        from app.core.config import settings

        original = settings.google_maps_api_key
        settings.google_maps_api_key = ""
        dependencies.get_veterinary_clinic_finder.cache_clear()
        try:
            self.assertIsNone(dependencies.get_veterinary_clinic_finder())
        finally:
            settings.google_maps_api_key = original
            dependencies.get_veterinary_clinic_finder.cache_clear()


if __name__ == "__main__":
    unittest.main()
