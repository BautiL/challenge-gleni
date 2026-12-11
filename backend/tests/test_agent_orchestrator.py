"""Unit tests for ``AgentOrchestrator`` using in-memory fakes."""

import json
import unittest

from app.application.services.agent_orchestrator import AgentOrchestrator
from app.application.services.events import (
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolResultEvent,
)
from app.application.services.history import HistoryPolicy
from app.domain import (
    AdopterContext,
    AgentProfile,
    Conversation,
    GeoLocation,
    HouseholdProfile,
    LLMProviderError,
    LLMStreamCompleted,
    LLMTextDelta,
    LLMToolCall,
    Message,
    Role,
    Scope,
    ToolCapability,
    ToolExecutionResult,
    ToolInvocation,
    ToolInvocationStatus,
)
from app.domain.enums import DwellingType
from app.domain.exceptions import AgentProfileNotFoundError, ConversationNotFoundError
from tests.fakes import (
    BarrierToolExecutor,
    FakeLLM,
    FakeToolExecutor,
    InMemoryAgentProfileRepository,
    InMemoryConversationRepository,
    InMemoryUnitOfWork,
)


def _build_profile() -> AgentProfile:
    return AgentProfile(
        id=1,
        name="adoption-agent",
        system_prompt="Eres un asistente de adopción responsable.",
        model_name="gpt-4o",
        capabilities=[
            ToolCapability(name="find_veterinarians", description=""),
            ToolCapability(name="list_social_accounts", description=""),
            ToolCapability(name="query_pet_care", description=""),
        ],
    )


def _build_conversation(
    *,
    context: AdopterContext | None = None,
    messages: list[Message] | None = None,
) -> Conversation:
    return Conversation(
        id=1,
        user_id=7,
        agent_profile_id=1,
        adopter_context=context or AdopterContext(),
        messages=list(messages or []),
    )


def _build_orchestrator(
    *,
    scripts,
    conversation: Conversation,
    tool_executor=None,
    max_iterations: int = 5,
    generate_summaries: bool = False,
):
    unit_of_work = InMemoryUnitOfWork(
        conversations=InMemoryConversationRepository([conversation]),
        agent_profiles=InMemoryAgentProfileRepository([_build_profile()]),
    )
    llm = FakeLLM(scripts)
    executor = tool_executor or FakeToolExecutor()
    orchestrator = AgentOrchestrator(
        unit_of_work=unit_of_work,
        llm=llm,
        tool_executor=executor,
        user_scopes=tuple(Scope),
        max_iterations=max_iterations,
        generate_summaries=generate_summaries,
    )
    return orchestrator, unit_of_work, llm, executor


class AgentOrchestratorStreamTests(unittest.IsolatedAsyncioTestCase):
    def test_legacy_profile_prompt_uses_veterinary_search_terms(self) -> None:
        profile = _build_profile()
        profile.system_prompt = (
            "Usá find_adoption_centers cuando pregunten por refugios o centros "
            "cercanos. No inventes centros."
        )

        prompt = AgentOrchestrator._build_system_prompt(
            profile, _build_conversation()
        )

        self.assertIn("find_veterinarians", prompt)
        self.assertIn("veterinarias cercanas", prompt)
        self.assertIn("No inventes veterinarias", prompt)
        self.assertNotIn("find_adoption_centers", prompt)
        self.assertNotIn("refugios", prompt)

    def test_system_prompt_includes_few_shot_examples(self) -> None:
        prompt = AgentOrchestrator._build_system_prompt(
            _build_profile(), _build_conversation()
        )

        self.assertIn("Ejemplos few-shot:", prompt)
        self.assertIn("find_veterinarians", prompt)
        self.assertIn("list_social_accounts", prompt)
        self.assertIn("query_pet_care", prompt)
        self.assertIn("citá las fuentes externas", prompt)

    def test_system_prompt_does_not_duplicate_few_shot_examples(self) -> None:
        profile = _build_profile()
        profile.system_prompt += (
            "\n\nEjemplos few-shot:\n"
            "Usuario: ejemplo existente."
        )

        prompt = AgentOrchestrator._build_system_prompt(
            profile, _build_conversation()
        )

        self.assertEqual(prompt.count("Ejemplos few-shot:"), 1)

    async def test_system_prompt_includes_saved_household_facts(self) -> None:
        conversation = _build_conversation(
            context=AdopterContext(
                household=HouseholdProfile(
                    dwelling_type=DwellingType.SMALL_APARTMENT,
                    has_children=False,
                    has_other_pets=True,
                    daily_hours_alone=6,
                )
            )
        )
        orchestrator, _, llm, _ = _build_orchestrator(
            scripts=[[LLMTextDelta("Te recomiendo evaluar un gato."), LLMStreamCompleted()]],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        _ = [event async for event in orchestrator.stream(turn, "¿Qué mascota sería ideal?")]

        system_prompt = llm.calls[0]["messages"][0].content
        self.assertIn("departamento pequeño", system_prompt)
        self.assertIn("Conviven niños: no.", system_prompt)
        self.assertIn("Hay otras mascotas: sí.", system_prompt)
        self.assertIn("sola 6 horas al día", system_prompt)
        self.assertIn("no vuelvas a preguntarlos", system_prompt)

    async def test_current_household_overrides_previous_recommendation(self) -> None:
        conversation = _build_conversation(
            context=AdopterContext(
                household=HouseholdProfile(
                    dwelling_type=DwellingType.HOUSE_WITH_YARD,
                    has_children=False,
                    has_other_pets=True,
                    daily_hours_alone=2,
                )
            ),
            messages=[
                Message(
                    sequence_number=1,
                    role=Role.USER,
                    content="¿Qué mascota recomendas?",
                ),
                Message(
                    sequence_number=2,
                    role=Role.ASSISTANT,
                    content="Recomiendo un gato para departamento pequeño.",
                ),
            ],
        )
        conversation.update_summary(
            "El adoptante vive en departamento pequeño y puede adoptar un gato."
        )
        orchestrator, _, llm, _ = _build_orchestrator(
            scripts=[
                [
                    LLMTextDelta("Recomiendo un perro."),
                    LLMStreamCompleted(
                        structured_output={
                            "answer": "Recomiendo un perro.",
                            "sources": [],
                        }
                    ),
                ],
                [
                    LLMTextDelta(
                        '{"summary":"El adoptante vive en casa con patio y '
                        'tiene otras mascotas."}'
                    ),
                    LLMStreamCompleted(
                        structured_output={
                            "summary": (
                                "El adoptante vive en casa con patio y tiene "
                                "otras mascotas."
                            )
                        }
                    ),
                ],
            ],
            conversation=conversation,
            generate_summaries=True,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(
                turn, "Cambié mi hogar: ahora tengo casa con patio"
            )
        ]

        self.assertIsInstance(events[-1], DoneEvent)
        system_prompt = llm.calls[0]["messages"][0].content
        self.assertIn("casa con patio", system_prompt)
        self.assertIn("perfil actual del hogar es la fuente de verdad", system_prompt)
        context_override = llm.calls[0]["messages"][-1].content
        self.assertIn("CONTEXTO ACTUAL AUTORITATIVO", context_override)
        self.assertIn("casa con patio", context_override)
        self.assertIn("Ignorá cualquier recomendación anterior", context_override)
        summary_prompt = llm.calls[1]["messages"][0].content
        self.assertIn("descartá conclusiones incompatibles", summary_prompt)
        self.assertNotIn(
            "El adoptante vive en departamento pequeño",
            summary_prompt,
        )

    async def test_system_prompt_signals_saved_location_without_coordinates(self) -> None:
        location = GeoLocation(
            latitude=19.43,
            longitude=-99.13,
        )
        conversation = _build_conversation(
            context=AdopterContext(location=location)
        )
        orchestrator, _, llm, _ = _build_orchestrator(
            scripts=[[LLMTextDelta("Hola"), LLMStreamCompleted()]],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        _ = [
            event
            async for event in orchestrator.stream(
                turn, "Busca veterinarias cercanas"
            )
        ]

        system_message = llm.calls[0]["messages"][0]
        self.assertIn("Hay una ubicación guardada", system_message.content)
        self.assertIn("no le pidas que la indique de nuevo", system_message.content)
        self.assertNotIn("19.43", system_message.content)
        self.assertNotIn("-99.13", system_message.content)

    async def test_simple_answer_streams_tokens_and_done(self) -> None:
        conversation = _build_conversation()
        orchestrator, unit_of_work, _, _ = _build_orchestrator(
            scripts=[
                [LLMTextDelta("Hola"), LLMTextDelta(" mundo"), LLMStreamCompleted()]
            ],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        events = [event async for event in orchestrator.stream(turn, "Busco un gato")]

        self.assertEqual(
            [type(event) for event in events], [TokenEvent, TokenEvent, DoneEvent]
        )
        self.assertEqual(events[0].text, "Hola")
        self.assertEqual(events[1].text, " mundo")
        done = events[-1]
        self.assertEqual(done.conversation_id, 1)
        self.assertEqual(
            [message.role for message in conversation.messages],
            [Role.USER, Role.ASSISTANT],
        )
        self.assertEqual(conversation.messages[1].content, "Hola mundo")
        self.assertEqual(done.message_id, conversation.messages[1].id)
        self.assertEqual(unit_of_work.commits, 2)

    async def test_tool_round_persists_tool_message_and_continues(self) -> None:
        tool_call = LLMToolCall(
            tool_call_id="call_1",
            tool_name="find_veterinarians",
            arguments={"radius_meters": 1000, "limit": 3, "open_now": None},
        )
        executor = FakeToolExecutor(
            {
                "find_veterinarians": ToolExecutionResult(
                    succeeded=True,
                    output={"veterinarians": [], "count": 0},
                    latency_ms=12,
                )
            }
        )
        conversation = _build_conversation()
        orchestrator, unit_of_work, llm, _ = _build_orchestrator(
            scripts=[
                [LLMTextDelta("Buscando."), LLMStreamCompleted(tool_calls=(tool_call,))],
                [LLMTextDelta("Listo."), LLMStreamCompleted()],
            ],
            conversation=conversation,
            tool_executor=executor,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(turn, "Busca veterinarias")
        ]

        self.assertTrue(any(isinstance(event, ToolResultEvent) for event in events))
        self.assertEqual(
            [message.role for message in conversation.messages],
            [Role.USER, Role.ASSISTANT, Role.TOOL, Role.ASSISTANT],
        )
        assistant = conversation.messages[1]
        self.assertEqual(len(assistant.tool_invocations), 1)
        self.assertEqual(
            assistant.tool_invocations[0].status, ToolInvocationStatus.EXECUTED
        )
        self.assertEqual(
            assistant.tool_invocations[0].output_payload,
            {"veterinarians": [], "count": 0},
        )
        self.assertEqual(conversation.messages[2].tool_call_id, "call_1")
        self.assertEqual(
            json.loads(conversation.messages[2].content),
            {"veterinarians": [], "count": 0},
        )
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(unit_of_work.commits, 4)

    async def test_final_response_requires_a_verified_external_source(self) -> None:
        tool_call = LLMToolCall(
            tool_call_id="call_1",
            tool_name="find_veterinarians",
            arguments={"radius_meters": 1000, "limit": 1, "open_now": None},
        )
        executor = FakeToolExecutor(
            {
                "find_veterinarians": ToolExecutionResult(
                    succeeded=True,
                    output={
                        "veterinarians": [
                            {
                                "name": "Veterinaria",
                                "maps_url": "https://maps.google.com/place/1",
                            }
                        ],
                        "count": 1,
                    },
                    latency_ms=12,
                )
            }
        )
        conversation = _build_conversation()
        orchestrator, _, _, _ = _build_orchestrator(
            scripts=[
                [LLMStreamCompleted(tool_calls=(tool_call,))],
                [
                    LLMTextDelta("Resultado."),
                    LLMStreamCompleted(
                        structured_output={"answer": "Resultado.", "sources": []}
                    ),
                ],
            ],
            conversation=conversation,
            tool_executor=executor,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(turn, "Buscá veterinarias")
        ]

        self.assertEqual(events[-1].code, "LLM_PROVIDER_ERROR")
        self.assertIn("verified source citation", events[-1].message)

    async def test_final_response_accepts_one_of_multiple_external_sources(
        self,
    ) -> None:
        tool_call = LLMToolCall(
            tool_call_id="call_1",
            tool_name="find_veterinarians",
            arguments={"radius_meters": 1000, "limit": 2, "open_now": None},
        )
        executor = FakeToolExecutor(
            {
                "find_veterinarians": ToolExecutionResult(
                    succeeded=True,
                    output={
                        "veterinarians": [
                            {
                                "name": "Veterinaria A",
                                "maps_url": "https://maps.google.com/place/a",
                            },
                            {
                                "name": "Veterinaria B",
                                "maps_url": "https://maps.google.com/place/b",
                            },
                        ],
                        "count": 2,
                    },
                    latency_ms=12,
                )
            }
        )
        conversation = _build_conversation()
        orchestrator, _, _, _ = _build_orchestrator(
            scripts=[
                [LLMStreamCompleted(tool_calls=(tool_call,))],
                [
                    LLMTextDelta("Resultado."),
                    LLMStreamCompleted(
                        structured_output={
                            "answer": "Resultado.",
                            "sources": [
                                {
                                    "title": "Veterinaria A",
                                    "url": "https://maps.google.com/place/a",
                                }
                            ],
                        }
                    ),
                ],
            ],
            conversation=conversation,
            tool_executor=executor,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(turn, "Buscá veterinarias")
        ]

        self.assertIsInstance(events[-1], DoneEvent)

    async def test_social_account_url_in_answer_repairs_missing_sources(self) -> None:
        tool_call = LLMToolCall(
            tool_call_id="call_1",
            tool_name="list_social_accounts",
            arguments={"zone": "Palermo", "species": "DOG"},
        )
        executor = FakeToolExecutor(
            {
                "list_social_accounts": ToolExecutionResult(
                    succeeded=True,
                    output={
                        "accounts": [
                            {
                                "display_name": "Adopciones Palermo",
                                "profile_url": "https://instagram.com/adopciones_palermo",
                            }
                        ],
                        "count": 1,
                        "source": "public_web_search",
                    },
                    latency_ms=12,
                )
            }
        )
        conversation = _build_conversation()
        orchestrator, _, _, _ = _build_orchestrator(
            scripts=[
                [LLMStreamCompleted(tool_calls=(tool_call,))],
                [
                    LLMTextDelta(
                        "Encontré Adopciones Palermo: "
                        "https://www.instagram.com/adopciones_palermo/"
                    ),
                    LLMStreamCompleted(
                        structured_output={
                            "answer": (
                                "Encontré Adopciones Palermo: "
                                "https://www.instagram.com/adopciones_palermo/"
                            ),
                            "sources": [],
                        }
                    ),
                ],
            ],
            conversation=conversation,
            tool_executor=executor,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(
                turn, "Buscá cuentas de adopción en Palermo"
            )
        ]

        self.assertIsInstance(events[-1], DoneEvent)

    async def test_final_response_rejects_unverified_citations(self) -> None:
        conversation = _build_conversation()
        orchestrator, _, _, _ = _build_orchestrator(
            scripts=[
                [
                    LLMTextDelta("Resultado."),
                    LLMStreamCompleted(
                        structured_output={
                            "answer": "Resultado.",
                            "sources": [
                                {
                                    "title": "Fuente inventada",
                                    "url": "https://example.com/fake",
                                }
                            ],
                        }
                    ),
                ]
            ],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(turn, "Dame una recomendación")
        ]

        self.assertEqual(events[-1].code, "LLM_PROVIDER_ERROR")
        self.assertIn("not returned by external tools", events[-1].message)

    async def test_previous_turn_sources_do_not_require_new_citations(self) -> None:
        previous_tool_call = ToolInvocation(
            tool_call_id="previous",
            tool_name="find_veterinarians",
            arguments={},
        )
        previous_tool_call.complete(
            {
                "veterinarians": [
                    {
                        "name": "Veterinaria",
                        "maps_url": "https://maps.google.com/place/1",
                    }
                ],
                "count": 1,
            },
            10,
        )
        conversation = _build_conversation(
            messages=[
                Message(sequence_number=1, role=Role.USER, content="Veterinarias"),
                Message(
                    sequence_number=2,
                    role=Role.ASSISTANT,
                    tool_invocations=[previous_tool_call],
                ),
                Message(
                    sequence_number=3,
                    role=Role.TOOL,
                    tool_call_id="previous",
                    content=json.dumps(previous_tool_call.output_payload),
                ),
            ]
        )
        orchestrator, _, _, _ = _build_orchestrator(
            scripts=[
                [
                    LLMTextDelta("Un gato sería compatible."),
                    LLMStreamCompleted(
                        structured_output={
                            "answer": "Un gato sería compatible.",
                            "sources": [],
                        }
                    ),
                ]
            ],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(
                turn, "¿Qué mascota recomendarías para mi hogar?"
            )
        ]

        self.assertIsInstance(events[-1], DoneEvent)

    async def test_generates_and_persists_rolling_summary(self) -> None:
        conversation = _build_conversation()
        orchestrator, _, llm, _ = _build_orchestrator(
            scripts=[
                [
                    LLMTextDelta("Adoptarías un gato."),
                    LLMStreamCompleted(
                        structured_output={
                            "answer": "Adoptarías un gato.",
                            "sources": [],
                        }
                    ),
                ],
                [
                    LLMTextDelta(
                        '{"summary":"El adoptante busca una mascota compatible."}'
                    ),
                    LLMStreamCompleted(
                        structured_output={
                            "summary": "El adoptante busca una mascota compatible."
                        }
                    ),
                ],
            ],
            conversation=conversation,
            generate_summaries=True,
        )

        turn = await orchestrator.prepare(1)
        events = [
            event
            async for event in orchestrator.stream(turn, "Quiero adoptar")
        ]

        self.assertIsInstance(events[-1], DoneEvent)
        self.assertEqual(
            conversation.rolling_summary,
            "El adoptante busca una mascota compatible.",
        )
        self.assertEqual(llm.calls[1]["response_schema"].name, "conversation_summary")

    async def test_max_iterations_rejects_pending_tools_and_emits_error(self) -> None:
        conversation = _build_conversation()
        scripts = [
            [
                LLMStreamCompleted(
                    tool_calls=(
                        LLMToolCall(
                            tool_call_id=f"call_{iteration}",
                            tool_name="find_veterinarians",
                            arguments={
                                "radius_meters": None,
                                "limit": None,
                                "open_now": None,
                            },
                        ),
                    )
                )
            ]
            for iteration in range(1, 6)
        ]
        orchestrator, unit_of_work, llm, executor = _build_orchestrator(
            scripts=scripts,
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        events = [event async for event in orchestrator.stream(turn, "Busca")]

        self.assertEqual(len(llm.calls), 5)
        self.assertIsInstance(events[-1], ErrorEvent)
        self.assertEqual(events[-1].code, "MAX_ITERATIONS_EXCEEDED")
        self.assertEqual(len(executor.invocations), 4)

        assistants = [
            message for message in conversation.messages if message.role == Role.ASSISTANT
        ]
        self.assertEqual(len(assistants), 5)
        self.assertEqual(
            assistants[0].tool_invocations[0].status, ToolInvocationStatus.EXECUTED
        )
        self.assertEqual(
            assistants[-1].tool_invocations[0].status, ToolInvocationStatus.REJECTED
        )

        tool_messages = [
            message for message in conversation.messages if message.role == Role.TOOL
        ]
        self.assertEqual(len(tool_messages), 5)
        self.assertEqual(
            json.loads(tool_messages[-1].content)["error"], "MAX_ITERATIONS_EXCEEDED"
        )

        # Every assistant tool call is followed by its TOOL result, so the
        # history sent to the model stays valid.
        for index, message in enumerate(conversation.messages):
            if message.role == Role.ASSISTANT and message.tool_invocations:
                following = conversation.messages[index + 1]
                self.assertEqual(following.role, Role.TOOL)
                self.assertEqual(
                    following.tool_call_id,
                    message.tool_invocations[0].tool_call_id,
                )

        self.assertEqual(unit_of_work.commits, 11)

    async def test_provider_error_mid_stream_persists_partial_text(self) -> None:
        conversation = _build_conversation()
        orchestrator, unit_of_work, _, _ = _build_orchestrator(
            scripts=[[LLMTextDelta("Parcial"), LLMProviderError("boom")]],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        events = [event async for event in orchestrator.stream(turn, "Hola")]

        self.assertEqual([type(event) for event in events], [TokenEvent, ErrorEvent])
        self.assertEqual(events[-1].code, "LLM_PROVIDER_ERROR")
        self.assertEqual(conversation.messages[-1].role, Role.ASSISTANT)
        self.assertEqual(conversation.messages[-1].content, "Parcial")
        self.assertEqual(unit_of_work.commits, 2)
        self.assertGreaterEqual(unit_of_work.rollbacks, 1)

    async def test_tools_execute_concurrently(self) -> None:
        conversation = _build_conversation()
        tool_calls = (
            LLMToolCall(
                tool_call_id="c1",
                tool_name="list_social_accounts",
                arguments={"zone": None, "species": None},
            ),
            LLMToolCall(
                tool_call_id="c2",
                tool_name="query_pet_care",
                arguments={"query": "gato", "species": None},
            ),
        )
        executor = BarrierToolExecutor(expected=2, timeout=1.0)
        orchestrator, _, _, _ = _build_orchestrator(
            scripts=[
                [LLMStreamCompleted(tool_calls=tool_calls)],
                [LLMStreamCompleted()],
            ],
            conversation=conversation,
            tool_executor=executor,
        )

        turn = await orchestrator.prepare(1)
        events = [event async for event in orchestrator.stream(turn, "Hola")]

        results = [event for event in events if isinstance(event, ToolResultEvent)]
        self.assertEqual(len(results), 2)
        self.assertTrue(
            all(result.status == ToolInvocationStatus.EXECUTED for result in results)
        )

    async def test_session_context_is_injected_only_into_tool_execution(self) -> None:
        context = AdopterContext(
            location=GeoLocation(19.4326, -99.1332, "CDMX"),
            household=HouseholdProfile(
                dwelling_type=DwellingType.LARGE_APARTMENT,
                has_children=True,
                has_other_pets=False,
                daily_hours_alone=6,
            ),
        )
        conversation = _build_conversation(context=context)
        tool_call = LLMToolCall(
            tool_call_id="c1",
            tool_name="query_pet_care",
            arguments={"query": "gato", "species": "CAT"},
        )
        executor = FakeToolExecutor()
        orchestrator, _, llm, _ = _build_orchestrator(
            scripts=[
                [LLMStreamCompleted(tool_calls=(tool_call,))],
                [LLMStreamCompleted()],
            ],
            conversation=conversation,
            tool_executor=executor,
        )

        turn = await orchestrator.prepare(1)
        _ = [event async for event in orchestrator.stream(turn, "Hola")]

        self.assertEqual(executor.contexts[0].location, context.location)
        self.assertEqual(executor.contexts[0].household, context.household)

        system_message = llm.calls[0]["messages"][0]
        self.assertEqual(system_message.role, Role.SYSTEM)
        self.assertIn("CDMX", system_message.content)
        self.assertNotIn("19.4326", system_message.content)

    async def test_client_disconnect_rolls_back(self) -> None:
        conversation = _build_conversation()
        orchestrator, unit_of_work, _, _ = _build_orchestrator(
            scripts=[
                [LLMTextDelta("Hola"), LLMTextDelta(" mundo"), LLMStreamCompleted()]
            ],
            conversation=conversation,
        )

        turn = await orchestrator.prepare(1)
        stream = orchestrator.stream(turn, "Hola")
        first = await stream.__anext__()
        self.assertEqual(first, TokenEvent("Hola"))
        await stream.aclose()

        self.assertGreaterEqual(unit_of_work.rollbacks, 1)


class _FailingCommitUnitOfWork(InMemoryUnitOfWork):
    async def commit(self) -> None:
        raise RuntimeError("database is down")


class AgentOrchestratorPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_persistence_failure_emits_terminal_error(self) -> None:
        conversation = _build_conversation()
        unit_of_work = _FailingCommitUnitOfWork(
            conversations=InMemoryConversationRepository([conversation]),
            agent_profiles=InMemoryAgentProfileRepository([_build_profile()]),
        )
        orchestrator = AgentOrchestrator(
            unit_of_work=unit_of_work,
            llm=FakeLLM([[LLMStreamCompleted()]]),
            tool_executor=FakeToolExecutor(),
            user_scopes=tuple(Scope),
        )

        turn = await orchestrator.prepare(1)
        events = [event async for event in orchestrator.stream(turn, "Hola")]

        self.assertIsInstance(events[-1], ErrorEvent)
        self.assertEqual(events[-1].code, "INTERNAL_ERROR")
        self.assertGreaterEqual(unit_of_work.rollbacks, 1)


class AgentOrchestratorPrepareTests(unittest.IsolatedAsyncioTestCase):
    async def test_prepare_raises_for_unknown_conversation(self) -> None:
        orchestrator = AgentOrchestrator(
            unit_of_work=InMemoryUnitOfWork(),
            llm=FakeLLM([[LLMStreamCompleted()]]),
            tool_executor=FakeToolExecutor(),
            user_scopes=tuple(Scope),
        )

        with self.assertRaises(ConversationNotFoundError):
            await orchestrator.prepare(999)

    async def test_prepare_raises_for_unknown_profile(self) -> None:
        conversation = Conversation(id=1, user_id=7, agent_profile_id=99)
        orchestrator = AgentOrchestrator(
            unit_of_work=InMemoryUnitOfWork(
                conversations=InMemoryConversationRepository([conversation]),
                agent_profiles=InMemoryAgentProfileRepository(),
            ),
            llm=FakeLLM([[LLMStreamCompleted()]]),
            tool_executor=FakeToolExecutor(),
            user_scopes=tuple(Scope),
        )

        with self.assertRaises(AgentProfileNotFoundError):
            await orchestrator.prepare(1)

    async def test_prepare_filters_capabilities_by_scope(self) -> None:
        conversation = _build_conversation()
        orchestrator = AgentOrchestrator(
            unit_of_work=InMemoryUnitOfWork(
                conversations=InMemoryConversationRepository([conversation]),
                agent_profiles=InMemoryAgentProfileRepository([_build_profile()]),
            ),
            llm=FakeLLM([[LLMStreamCompleted()]]),
            tool_executor=FakeToolExecutor(),
            user_scopes=(Scope.QUERY_PET_CARE,),
        )

        turn = await orchestrator.prepare(1)

        self.assertEqual(
            [capability.name for capability in turn.allowed_capabilities],
            ["query_pet_care"],
        )


class HistoryPolicyTests(unittest.TestCase):
    def test_keeps_only_the_last_messages(self) -> None:
        messages = [
            Message(sequence_number=index, role=Role.USER, content=str(index))
            for index in range(1, 26)
        ]

        trimmed = HistoryPolicy(max_messages=20).trim(messages)

        self.assertEqual(len(trimmed), 20)
        self.assertEqual(trimmed[0].sequence_number, 6)

    def test_does_not_start_with_an_orphan_tool_message(self) -> None:
        messages = [
            Message(sequence_number=1, role=Role.USER, content="q"),
            Message(
                sequence_number=2,
                role=Role.ASSISTANT,
                tool_invocations=[ToolInvocation("c1", "query_pet_care", {})],
            ),
            Message(sequence_number=3, role=Role.TOOL, tool_call_id="c1", content="{}"),
            Message(sequence_number=4, role=Role.USER, content="q2"),
        ]

        trimmed = HistoryPolicy(max_messages=2).trim(messages)

        self.assertEqual([message.sequence_number for message in trimmed], [2, 3, 4])

    def test_drops_trailing_assistant_without_tool_results(self) -> None:
        messages = [
            Message(sequence_number=1, role=Role.USER, content="q"),
            Message(
                sequence_number=2,
                role=Role.ASSISTANT,
                tool_invocations=[ToolInvocation("c1", "query_pet_care", {})],
            ),
        ]

        trimmed = HistoryPolicy(max_messages=20).trim(messages)

        self.assertEqual([message.sequence_number for message in trimmed], [1])

    def test_rejects_invalid_window(self) -> None:
        with self.assertRaises(ValueError):
            HistoryPolicy(max_messages=0)


if __name__ == "__main__":
    unittest.main()
