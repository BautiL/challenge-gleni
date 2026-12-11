"""Agent orchestrator: the use case that runs one chat turn end to end.

The orchestrator owns the turn lifecycle: it appends the user message, drives
the LLM/tool loop, persists intermediate state at explicit transaction
boundaries and yields transport-agnostic service events. It never talks HTTP,
SSE, LangChain or SQLAlchemy directly.

Two entry points coexist:

* ``prepare``/``stream`` keep working with an externally supplied unit of work
  (unit tests and non-HTTP callers);
* ``handle_user_message`` opens its own turn scope from a ``TurnScopeFactory``
  so the database session lives exactly as long as the HTTP stream.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from app.application.services.capabilities import resolve_capabilities
from app.application.services.events import (
    AgentEvent,
    DoneEvent,
    ErrorEvent,
    TokenEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from app.application.services.history import HistoryPolicy
from app.application.services.prompts import FEW_SHOT_EXAMPLES
from app.application.services.prompts import (
    SOURCE_CITATION_INSTRUCTION,
    SUMMARY_INSTRUCTION,
)
from app.application.services.turn_scope import TurnScopeFactory
from app.domain import (
    AgentProfile,
    Conversation,
    DwellingType,
    GeoLocation,
    HouseholdProfile,
    LLMPort,
    LLMStreamCompleted,
    LLMTextDelta,
    Message,
    Role,
    Scope,
    ToolCapability,
    ToolExecutionContext,
    ToolExecutionResult,
    ToolExecutorPort,
    ToolInvocation,
    UnitOfWork,
)
from app.domain.exceptions import (
    AgentProfileNotFoundError,
    ConversationAccessDeniedError,
    ConversationNotFoundError,
    LLMProviderError,
)
from app.infrastructure.ai.response_schemas import (
    FINAL_RESPONSE_SCHEMA,
    SUMMARY_SCHEMA,
)

MAX_ITERATIONS = 5

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedTurn:
    """Everything the streaming phase needs, validated before the HTTP stream opens."""

    conversation: Conversation
    profile: AgentProfile
    allowed_capabilities: tuple[ToolCapability, ...]
    system_prompt: str


class AgentOrchestrator:
    """Runs the LLM/tool loop for one conversation turn."""

    def __init__(
        self,
        *,
        llm: LLMPort,
        user_scopes: Iterable[Scope],
        unit_of_work: UnitOfWork | None = None,
        tool_executor: ToolExecutorPort | None = None,
        turn_scope_factory: TurnScopeFactory | None = None,
        max_iterations: int = MAX_ITERATIONS,
        history_policy: HistoryPolicy | None = None,
        generate_summaries: bool = False,
    ) -> None:
        if max_iterations < 1:
            raise ValueError(f"max_iterations must be at least 1, got {max_iterations}")
        if turn_scope_factory is None and (
            unit_of_work is None or tool_executor is None
        ):
            raise ValueError(
                "Provide either turn_scope_factory or both unit_of_work and tool_executor"
            )
        self._unit_of_work = unit_of_work
        self._tool_executor = tool_executor
        self._turn_scope_factory = turn_scope_factory
        self._llm = llm
        self._user_scopes = frozenset(user_scopes)
        self._max_iterations = max_iterations
        self._history_policy = history_policy or HistoryPolicy()
        self._generate_summaries = generate_summaries

    async def prepare(
        self,
        conversation_id: int,
        *,
        expected_user_id: int | None = None,
        location: GeoLocation | None = None,
        household: HouseholdProfile | None = None,
    ) -> PreparedTurn:
        """Load the conversation and profile, and resolve the authorized tools.

        Args:
            conversation_id: aggregate to load.
            expected_user_id: when provided, ownership is verified.
            location: optional per-turn override of the adopter's location.
            household: optional per-turn override of the household profile.

        Raises:
            ConversationNotFoundError: if the conversation does not exist.
            ConversationAccessDeniedError: if it belongs to another user.
            AgentProfileNotFoundError: if its agent profile does not exist.
        """
        return await self._prepare_turn(
            self._require_unit_of_work(),
            conversation_id,
            expected_user_id=expected_user_id,
            location=location,
            household=household,
        )

    async def stream(
        self, turn: PreparedTurn, user_content: str
    ) -> AsyncIterator[AgentEvent]:
        """Persist the user message and stream the assistant turn.

        Cancellation or client disconnection rolls back whatever was not yet
        committed; previously committed messages are preserved.
        """
        inner = self._stream_guarded(
            turn,
            user_content,
            self._require_unit_of_work(),
            self._require_tool_executor(),
        )
        try:
            async for event in inner:
                yield event
        finally:
            await inner.aclose()

    async def handle_user_message(
        self,
        conversation_id: int,
        user_content: str,
        *,
        user_id: int,
        location: GeoLocation | None = None,
        household: HouseholdProfile | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """Run one turn end to end, opening and closing its database scope.

        When the orchestrator was built with a ``turn_scope_factory`` the
        session lives until the iterator is closed, which is exactly the
        lifetime of an SSE response. Ownership is checked before anything is
        written, and the terminal event is always ``done`` or ``error``.
        """
        if not user_content or not user_content.strip():
            yield ErrorEvent(
                code="INVALID_REQUEST",
                message="El contenido del mensaje no puede estar vacío.",
            )
            return

        if self._turn_scope_factory is None:
            unit_of_work = self._require_unit_of_work()
            tool_executor = self._require_tool_executor()
            try:
                turn = await self._prepare_turn(
                    unit_of_work,
                    conversation_id,
                    expected_user_id=user_id,
                    location=location,
                    household=household,
                )
            except ConversationNotFoundError as exc:
                yield ErrorEvent(code="CONVERSATION_NOT_FOUND", message=str(exc))
                return
            except ConversationAccessDeniedError as exc:
                yield ErrorEvent(code="ACCESS_DENIED", message=str(exc))
                return
            except AgentProfileNotFoundError as exc:
                yield ErrorEvent(code="AGENT_PROFILE_NOT_FOUND", message=str(exc))
                return
            inner = self._stream_guarded(
                turn, user_content, unit_of_work, tool_executor
            )
            try:
                async for event in inner:
                    yield event
            finally:
                await inner.aclose()
            return

        try:
            async with self._turn_scope_factory() as scope:
                turn = await self._prepare_turn(
                    scope.unit_of_work,
                    conversation_id,
                    expected_user_id=user_id,
                    location=location,
                    household=household,
                )
                inner = self._stream_guarded(
                    turn,
                    user_content,
                    scope.unit_of_work,
                    scope.tool_executor,
                )
                try:
                    async for event in inner:
                        yield event
                finally:
                    await inner.aclose()
        except (asyncio.CancelledError, GeneratorExit):
            raise
        except ConversationNotFoundError as exc:
            yield ErrorEvent(code="CONVERSATION_NOT_FOUND", message=str(exc))
        except ConversationAccessDeniedError as exc:
            yield ErrorEvent(code="ACCESS_DENIED", message=str(exc))
        except AgentProfileNotFoundError as exc:
            yield ErrorEvent(code="AGENT_PROFILE_NOT_FOUND", message=str(exc))
        except Exception as exc:  # never end a started stream without a terminal event
            logger.exception("Unexpected failure while opening a turn")
            yield ErrorEvent(
                code="INTERNAL_ERROR",
                message=f"Error interno al procesar el turno: {exc}",
            )

    async def _prepare_turn(
        self,
        unit_of_work: UnitOfWork,
        conversation_id: int,
        *,
        expected_user_id: int | None = None,
        location: GeoLocation | None = None,
        household: HouseholdProfile | None = None,
    ) -> PreparedTurn:
        conversation = await unit_of_work.conversations.find_by_id(conversation_id)
        if conversation is None:
            raise ConversationNotFoundError(conversation_id)
        if expected_user_id is not None and conversation.user_id != expected_user_id:
            raise ConversationAccessDeniedError(conversation_id, expected_user_id)

        # Per-turn context updates are applied to the aggregate and persisted
        # with the user message in TX1. Coordinates never reach the model.
        if location is not None:
            conversation.update_location(location)
        if household is not None:
            conversation.update_household(household)

        profile = await unit_of_work.agent_profiles.find_by_id(
            conversation.agent_profile_id
        )
        if profile is None:
            raise AgentProfileNotFoundError(conversation.agent_profile_id)

        allowed_capabilities = tuple(
            capability
            for capability in resolve_capabilities(
                capability.name for capability in profile.capabilities
            )
            if capability.is_authorized(self._user_scopes)
        )
        return PreparedTurn(
            conversation=conversation,
            profile=profile,
            allowed_capabilities=allowed_capabilities,
            system_prompt=self._build_system_prompt(profile, conversation),
        )

    async def _stream_guarded(
        self,
        turn: PreparedTurn,
        user_content: str,
        unit_of_work: UnitOfWork,
        tool_executor: ToolExecutorPort,
    ) -> AsyncIterator[AgentEvent]:
        try:
            async for event in self._stream_turn(
                turn, user_content, unit_of_work, tool_executor
            ):
                yield event
        except (asyncio.CancelledError, GeneratorExit):
            await unit_of_work.rollback()
            raise
        except ConversationNotFoundError as exc:
            await unit_of_work.rollback()
            yield ErrorEvent(code="CONVERSATION_NOT_FOUND", message=str(exc))
        except ConversationAccessDeniedError as exc:
            await unit_of_work.rollback()
            yield ErrorEvent(code="ACCESS_DENIED", message=str(exc))
        except AgentProfileNotFoundError as exc:
            await unit_of_work.rollback()
            yield ErrorEvent(code="AGENT_PROFILE_NOT_FOUND", message=str(exc))
        except LLMProviderError as exc:
            await unit_of_work.rollback()
            yield ErrorEvent(
                code="LLM_PROVIDER_ERROR",
                message=str(exc) or "El proveedor de LLM falló durante la respuesta.",
            )
        except Exception as exc:  # never end a started stream without a terminal event
            logger.exception("Unexpected failure while processing a turn")
            await unit_of_work.rollback()
            yield ErrorEvent(
                code="INTERNAL_ERROR",
                message=f"Error interno al procesar el turno: {exc}",
            )

    async def _stream_turn(
        self,
        turn: PreparedTurn,
        user_content: str,
        unit_of_work: UnitOfWork,
        tool_executor: ToolExecutorPort,
    ) -> AsyncIterator[AgentEvent]:
        conversation = turn.conversation
        conversation_id = conversation.id
        if conversation_id is None:
            raise ValueError("A prepared conversation must have an identifier")

        conversation.add_message(
            Message(
                sequence_number=conversation.next_sequence_number(),
                role=Role.USER,
                content=user_content,
            )
        )
        await self._persist(unit_of_work, conversation)
        current_turn_tool_invocations: list[ToolInvocation] = []

        for iteration in range(1, self._max_iterations + 1):
            assistant_text = ""
            completed: LLMStreamCompleted | None = None

            try:
                async for event in self._llm.stream(
                    profile=turn.profile,
                    messages=self._build_llm_messages(turn, conversation),
                    tools=turn.allowed_capabilities,
                    response_schema=FINAL_RESPONSE_SCHEMA,
                ):
                    if isinstance(event, LLMTextDelta):
                        assistant_text += event.text
                        yield TokenEvent(text=event.text)
                    elif isinstance(event, LLMStreamCompleted):
                        completed = event
            except LLMProviderError as exc:
                await self._persist_partial_assistant(
                    unit_of_work, conversation, assistant_text
                )
                yield ErrorEvent(
                    code="LLM_PROVIDER_ERROR",
                    message=str(exc) or "El proveedor de LLM falló durante la respuesta.",
                )
                return
            except Exception as exc:  # defensive: adapters should raise LLMProviderError
                await self._persist_partial_assistant(
                    unit_of_work, conversation, assistant_text
                )
                yield ErrorEvent(
                    code="LLM_PROVIDER_ERROR",
                    message=f"Fallo inesperado del proveedor de LLM: {exc}",
                )
                return

            if completed is None:
                await self._persist_partial_assistant(
                    unit_of_work, conversation, assistant_text
                )
                yield ErrorEvent(
                    code="LLM_PROVIDER_ERROR",
                    message="El proveedor cerró el stream sin completar la respuesta.",
                )
                return

            assistant = Message(
                sequence_number=conversation.next_sequence_number(),
                role=Role.ASSISTANT,
                content=assistant_text or None,
                token_usage=completed.token_usage,
                tool_invocations=[
                    ToolInvocation(
                        tool_call_id=tool_call.tool_call_id,
                        tool_name=tool_call.tool_name,
                        arguments=dict(tool_call.arguments),
                    )
                    for tool_call in completed.tool_calls
                ],
            )
            conversation.add_message(assistant)

            if not completed.tool_calls:
                structured_output = completed.structured_output
                if structured_output is None:
                    raise LLMProviderError(
                        "The model final response did not include structured output."
                    )
                self._validate_citations(
                    structured_output,
                    current_turn_tool_invocations,
                )
                if self._generate_summaries:
                    summary = await self._generate_summary(
                        turn,
                        conversation,
                    )
                    conversation.update_summary(summary)
                await self._persist(unit_of_work, conversation)
                yield DoneEvent(
                    conversation_id=conversation_id,
                    message_id=assistant.id,
                    token_usage=completed.token_usage,
                )
                return

            await self._persist(unit_of_work, conversation)

            if iteration == self._max_iterations:
                await self._reject_exhausted_tools(
                    unit_of_work, conversation, assistant
                )
                yield ErrorEvent(
                    code="MAX_ITERATIONS_EXCEEDED",
                    message=(
                        "El agente superó el número máximo de iteraciones de herramientas "
                        "sin producir una respuesta final."
                    ),
                )
                return

            current_turn_tool_invocations.extend(assistant.tool_invocations)

            for invocation in assistant.tool_invocations:
                yield ToolCallEvent(
                    tool_call_id=invocation.tool_call_id,
                    tool_name=invocation.tool_name,
                    arguments=dict(invocation.arguments),
                )

            results = await self._execute_tools(tool_executor, assistant, conversation)
            for invocation, result in results:
                if result.succeeded:
                    invocation.complete(result.output, result.latency_ms)
                else:
                    invocation.fail(result.output, result.latency_ms)

            for invocation, result in results:
                conversation.add_message(
                    Message(
                        sequence_number=conversation.next_sequence_number(),
                        role=Role.TOOL,
                        tool_call_id=invocation.tool_call_id,
                        content=json.dumps(result.output, ensure_ascii=False, default=str),
                    )
                )
            await self._persist(unit_of_work, conversation)

            for invocation, result in results:
                yield ToolResultEvent(
                    tool_call_id=invocation.tool_call_id,
                    tool_name=invocation.tool_name,
                    status=invocation.status,
                    output=result.output,
                    latency_ms=result.latency_ms,
                )

    async def _generate_summary(
        self,
        turn: PreparedTurn,
        conversation: Conversation,
    ) -> str:
        messages = [
            Message(
                sequence_number=0,
                role=Role.SYSTEM,
                content=(
                    SUMMARY_INSTRUCTION
                    + "\n\n"
                    + self._build_system_prompt(
                        turn.profile,
                        conversation,
                        include_rolling_summary=False,
                    )
                ),
            ),
            *self._history_policy.trim(conversation.messages),
        ]
        structured_output: dict[str, Any] | None = None
        async for event in self._llm.stream(
            profile=turn.profile,
            messages=messages,
            tools=[],
            response_schema=SUMMARY_SCHEMA,
        ):
            if isinstance(event, LLMStreamCompleted):
                structured_output = event.structured_output
        if structured_output is None:
            raise LLMProviderError(
                "The model did not return a structured conversation summary."
            )
        summary = structured_output.get("summary")
        if not isinstance(summary, str) or not summary.strip():
            raise LLMProviderError(
                "The model returned an invalid conversation summary."
            )
        return summary.strip()

    @staticmethod
    def _validate_citations(
        structured_output: dict[str, Any],
        tool_invocations: list[ToolInvocation],
    ) -> None:
        required_sources = {
            AgentOrchestrator._normalize_url(url): (url, title)
            for invocation in tool_invocations
            for url, title in AgentOrchestrator._external_sources(invocation)
        }
        citations = structured_output.get("sources", [])
        cited_urls = {
            AgentOrchestrator._normalize_url(citation["url"])
            for citation in citations
            if isinstance(citation, dict) and isinstance(citation.get("url"), str)
        }
        answer = structured_output.get("answer")
        if required_sources and not (required_sources.keys() & cited_urls):
            if isinstance(answer, str):
                answer_urls = {
                    normalized
                    for normalized in required_sources
                    if normalized
                    in {
                        AgentOrchestrator._normalize_url(url)
                        for url in re.findall(r"https?://[^\s<>)\]]+", answer)
                    }
                }
                if answer_urls:
                    source_url, title = required_sources[next(iter(answer_urls))]
                    citations.append({"title": title, "url": source_url})
                    cited_urls.update(answer_urls)
        if required_sources and not (required_sources.keys() & cited_urls):
            raise LLMProviderError(
                "The final response omitted a verified source citation."
            )
        unexpected_urls = cited_urls - required_sources.keys()
        if unexpected_urls:
            raise LLMProviderError(
                "The final response cited URLs not returned by external tools."
            )

    @staticmethod
    def _normalize_url(value: str) -> str:
        candidate = value.strip()
        try:
            parts = urlsplit(candidate)
            hostname = parts.hostname
            if not parts.scheme or hostname is None:
                return candidate.rstrip("/")
            host = hostname.lower()
            if host.startswith("www."):
                host = host[4:]
            port = parts.port
            netloc = f"{host}:{port}" if port is not None else host
            path = parts.path.rstrip("/")
            return urlunsplit(
                (parts.scheme.lower(), netloc, path, parts.query, parts.fragment)
            )
        except ValueError:
            return candidate.rstrip("/")

    @staticmethod
    def _external_sources(invocation: ToolInvocation) -> list[tuple[str, str]]:
        output = invocation.output_payload
        if not isinstance(output, dict):
            return []
        sources: list[tuple[str, str]] = []
        for veterinarian in output.get("veterinarians", []):
            if isinstance(veterinarian, dict) and isinstance(
                veterinarian.get("maps_url"), str
            ):
                title = veterinarian.get("name")
                sources.append(
                    (
                        veterinarian["maps_url"],
                        title if isinstance(title, str) and title else "Veterinaria",
                    )
                )
        for account in output.get("accounts", []):
            if isinstance(account, dict) and isinstance(
                account.get("profile_url"), str
            ):
                title = account.get("display_name")
                sources.append(
                    (
                        account["profile_url"],
                        title if isinstance(title, str) and title else "Cuenta de adopción",
                    )
                )
        for guideline in output.get("guidelines", []):
            if isinstance(guideline, dict) and isinstance(
                guideline.get("source"), str
            ):
                sources.append((guideline["source"], "Fuente de cuidado"))
        return sources

    @staticmethod
    def _build_system_prompt(
        profile: AgentProfile,
        conversation: Conversation,
        *,
        include_rolling_summary: bool = True,
    ) -> str:
        """Compose the system prompt with the profile and available adopter context.

        Exact coordinates are excluded; the saved household profile is included
        so the model can make relevant compatibility recommendations.
        """
        profile_prompt = profile.system_prompt.strip()
        profile_prompt = profile_prompt.replace(
            "find_adoption_centers", "find_veterinarians"
        )
        profile_prompt = profile_prompt.replace(
            "refugios o centros cercanos", "veterinarias cercanas"
        )
        profile_prompt = profile_prompt.replace("centros de adopción", "veterinarias")
        profile_prompt = profile_prompt.replace(
            "No inventes centros", "No inventes veterinarias"
        )
        parts = [profile_prompt]
        if "Ejemplos few-shot:" not in profile_prompt:
            parts.append(FEW_SHOT_EXAMPLES.strip())
        parts.append(
            "Para buscar veterinarias cercanas, usá la herramienta "
            "find_veterinarians."
        )
        parts.append(SOURCE_CITATION_INSTRUCTION)
        if include_rolling_summary and conversation.rolling_summary:
            parts.append(
                "Resumen de la conversación hasta ahora:\n"
                + conversation.rolling_summary.strip()
            )
        location = conversation.adopter_context.location
        if location is not None:
            parts.append(
                "Hay una ubicación guardada en el contexto del adoptante. "
                "Usala automáticamente para las herramientas que la necesiten; "
                "no le pidas que la indique de nuevo. Las coordenadas no se "
                "incluyen en este mensaje."
            )
            if location.neighborhood_or_city:
                parts.append(
                    f"El adoptante se encuentra en {location.neighborhood_or_city}."
                )
        else:
            parts.append(
                "No hay una ubicación guardada en el contexto del adoptante. "
                "Si una herramienta necesita una ubicación, pedísela antes de usarla."
            )

        household = conversation.adopter_context.household
        if household is None:
            parts.append(
                "No hay datos del hogar guardados. Si son necesarios para una "
                "recomendación, pedí únicamente los datos que falten."
            )
        else:
            household_facts: list[str] = []
            if household.dwelling_type is not None:
                dwelling_type_labels = {
                    DwellingType.SMALL_APARTMENT: "departamento pequeño",
                    DwellingType.LARGE_APARTMENT: "departamento amplio",
                    DwellingType.HOUSE_NO_YARD: "casa sin patio",
                    DwellingType.HOUSE_WITH_YARD: "casa con patio",
                }
                household_facts.append(
                    f"Tipo de vivienda: {dwelling_type_labels[household.dwelling_type]}."
                )
            if household.has_children is not None:
                children = "sí" if household.has_children else "no"
                household_facts.append(f"Conviven niños: {children}.")
            if household.has_other_pets is not None:
                other_pets = "sí" if household.has_other_pets else "no"
                household_facts.append(f"Hay otras mascotas: {other_pets}.")
            if household.daily_hours_alone is not None:
                household_facts.append(
                    f"La mascota estaría sola {household.daily_hours_alone} "
                    "horas al día."
                )

            if household_facts:
                parts.append(
                    "Datos del hogar compartidos para orientar recomendaciones "
                    "de compatibilidad:\n- "
                    + "\n- ".join(household_facts)
                    + "\nUsá estos datos y no vuelvas a preguntarlos. Si necesitás "
                    "más información, preguntá solo por los datos que falten."
                )
            else:
                parts.append(
                    "Hay un perfil del hogar guardado, pero no contiene datos "
                    "completos. Si son necesarios para una recomendación, pedí "
                    "únicamente los datos que falten."
                )
        parts.append(
            "El perfil actual del hogar es la fuente de verdad. Si cambió respecto "
            "de respuestas anteriores, ignorá esas recomendaciones antiguas y "
            "recalculá la respuesta usando únicamente el perfil actual."
        )
        return "\n\n".join(part for part in parts if part)

    def _build_llm_messages(
        self, turn: PreparedTurn, conversation: Conversation
    ) -> list[Message]:
        system_message = Message(
            sequence_number=0,
            role=Role.SYSTEM,
            content=turn.system_prompt,
        )
        context_override = Message(
            sequence_number=0,
            role=Role.SYSTEM,
            content=self._build_context_override(conversation),
        )
        return [
            system_message,
            *self._history_policy.trim(conversation.messages),
            context_override,
        ]

    @staticmethod
    def _build_context_override(conversation: Conversation) -> str:
        household = conversation.adopter_context.household
        if household is None:
            return (
                "CONTEXTO ACTUAL AUTORITATIVO: no hay perfil del hogar. "
                "Ignorá recomendaciones anteriores que dependan de un hogar "
                "que ya no está definido."
            )

        facts = []
        if household.dwelling_type is not None:
            dwelling_type_labels = {
                DwellingType.SMALL_APARTMENT: "departamento pequeño",
                DwellingType.LARGE_APARTMENT: "departamento amplio",
                DwellingType.HOUSE_NO_YARD: "casa sin patio",
                DwellingType.HOUSE_WITH_YARD: "casa con patio",
            }
            facts.append(
                f"vivienda: {dwelling_type_labels[household.dwelling_type]}"
            )
        if household.has_children is not None:
            facts.append(
                "niños: " + ("sí" if household.has_children else "no")
            )
        if household.has_other_pets is not None:
            facts.append(
                "otras mascotas: "
                + ("sí" if household.has_other_pets else "no")
            )
        if household.daily_hours_alone is not None:
            facts.append(
                f"horas sola por día: {household.daily_hours_alone}"
            )

        return (
            "CONTEXTO ACTUAL AUTORITATIVO DEL HOGAR: "
            + ("; ".join(facts) if facts else "perfil incompleto")
            + ". Recalculá la recomendación con estos datos. "
            "Ignorá cualquier recomendación anterior incompatible."
        )

    async def _execute_tools(
        self,
        tool_executor: ToolExecutorPort,
        assistant: Message,
        conversation: Conversation,
    ) -> list[tuple[ToolInvocation, ToolExecutionResult]]:
        """Run every requested tool concurrently and return results in call order."""
        context = ToolExecutionContext(
            location=conversation.adopter_context.location,
            household=conversation.adopter_context.household,
        )
        invocations = assistant.tool_invocations
        results = await asyncio.gather(
            *(self._execute_one(tool_executor, invocation, context) for invocation in invocations)
        )
        return list(zip(invocations, results, strict=True))

    @staticmethod
    async def _execute_one(
        tool_executor: ToolExecutorPort,
        invocation: ToolInvocation,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        try:
            return await tool_executor.execute(invocation, context)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # defensive: the port contract forbids raising
            return ToolExecutionResult.failure(
                "TOOL_EXECUTION_ERROR",
                str(exc) or f"La herramienta '{invocation.tool_name}' falló.",
            )

    async def _reject_exhausted_tools(
        self,
        unit_of_work: UnitOfWork,
        conversation: Conversation,
        assistant: Message,
    ) -> None:
        for invocation in assistant.tool_invocations:
            invocation.reject()
        for invocation in assistant.tool_invocations:
            conversation.add_message(
                Message(
                    sequence_number=conversation.next_sequence_number(),
                    role=Role.TOOL,
                    tool_call_id=invocation.tool_call_id,
                    content=json.dumps(
                        {
                            "error": "MAX_ITERATIONS_EXCEEDED",
                            "message": (
                                "Se alcanzó el límite de iteraciones de herramientas; "
                                "la llamada no fue ejecutada."
                            ),
                        },
                        ensure_ascii=False,
                    ),
                )
            )
        await self._persist(unit_of_work, conversation)

    async def _persist(
        self, unit_of_work: UnitOfWork, conversation: Conversation
    ) -> None:
        try:
            await unit_of_work.conversations.update(conversation)
            await unit_of_work.commit()
        except Exception:
            await unit_of_work.rollback()
            raise

    async def _persist_partial_assistant(
        self,
        unit_of_work: UnitOfWork,
        conversation: Conversation,
        text: str,
    ) -> None:
        """Best-effort persistence of text received before a provider failure."""
        await unit_of_work.rollback()
        if not text.strip():
            return
        try:
            conversation.add_message(
                Message(
                    sequence_number=conversation.next_sequence_number(),
                    role=Role.ASSISTANT,
                    content=text,
                )
            )
            await unit_of_work.conversations.update(conversation)
            await unit_of_work.commit()
        except Exception:
            await unit_of_work.rollback()

    def _require_unit_of_work(self) -> UnitOfWork:
        if self._unit_of_work is None:
            raise RuntimeError(
                "This orchestrator was built with a turn_scope_factory; "
                "use handle_user_message() instead of prepare()/stream()."
            )
        return self._unit_of_work

    def _require_tool_executor(self) -> ToolExecutorPort:
        if self._tool_executor is None:
            raise RuntimeError(
                "This orchestrator was built with a turn_scope_factory; "
                "use handle_user_message() instead of prepare()/stream()."
            )
        return self._tool_executor
