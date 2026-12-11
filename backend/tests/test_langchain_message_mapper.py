"""Unit tests for the LangChain message/tool-call mapping (no OpenAI calls)."""

import unittest
from unittest.mock import patch

from langchain_core.messages import (
    AIMessage,
    AIMessageChunk,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)

from app.application.services.capabilities import CAPABILITY_REGISTRY
from app.domain import AgentProfile, Message, Role, ToolInvocation
from app.domain.exceptions import LLMProviderError
from app.infrastructure.ai import langchain_openai_adapter as adapter_module
from app.infrastructure.ai.langchain_openai_adapter import (
    LangChainOpenAIAdapter,
    _to_completed,
    _to_langchain_messages,
    _to_token_usage,
    _to_tool_specs,
)
from app.application.services.response_schemas import FINAL_RESPONSE_SCHEMA


class _Chunk:
    """Minimal stand-in for an accumulated ``AIMessageChunk``."""

    def __init__(self, tool_calls=None, usage_metadata=None, response_metadata=None):
        self.tool_calls = tool_calls or []
        self.usage_metadata = usage_metadata
        self.response_metadata = response_metadata or {}


class LangChainMessageMapperTests(unittest.TestCase):
    def test_maps_every_role(self) -> None:
        messages = [
            Message(sequence_number=0, role=Role.SYSTEM, content="system"),
            Message(sequence_number=1, role=Role.USER, content="user"),
            Message(sequence_number=2, role=Role.ASSISTANT, content="assistant"),
            Message(
                sequence_number=3,
                role=Role.ASSISTANT,
                content=None,
                tool_invocations=[
                    ToolInvocation(
                        tool_call_id="c1",
                        tool_name="find_veterinarians",
                        arguments={"radius_meters": 1000},
                    )
                ],
            ),
            Message(
                sequence_number=4,
                role=Role.TOOL,
                tool_call_id="c1",
                content="{}",
            ),
        ]

        translated = _to_langchain_messages(messages)

        self.assertIsInstance(translated[0], SystemMessage)
        self.assertIsInstance(translated[1], HumanMessage)
        self.assertIsInstance(translated[2], AIMessage)
        self.assertIsInstance(translated[3], AIMessage)
        self.assertIsInstance(translated[4], ToolMessage)
        self.assertEqual(translated[3].tool_calls[0]["name"], "find_veterinarians")
        self.assertEqual(
            translated[3].tool_calls[0]["args"], {"radius_meters": 1000}
        )
        self.assertEqual(translated[4].tool_call_id, "c1")

    def test_tool_message_without_id_is_rejected(self) -> None:
        with self.assertRaises(LLMProviderError):
            _to_langchain_messages(
                [Message(sequence_number=1, role=Role.TOOL, content="{}")]
            )


class LangChainCompletionMapperTests(unittest.TestCase):
    def test_normalizes_tool_calls_usage_and_finish_reason(self) -> None:
        completed = _to_completed(
            _Chunk(
                tool_calls=[
                    {
                        "id": "c1",
                        "name": "query_pet_care",
                        "args": '{"query": "gato", "species": "CAT"}',
                    }
                ],
                usage_metadata={"input_tokens": 10, "output_tokens": 4},
                response_metadata={"finish_reason": "tool_calls"},
            )
        )

        self.assertEqual(len(completed.tool_calls), 1)
        self.assertEqual(
            completed.tool_calls[0].arguments, {"query": "gato", "species": "CAT"}
        )
        self.assertIsNotNone(completed.token_usage)
        self.assertEqual(completed.token_usage.prompt_tokens, 10)
        self.assertEqual(completed.token_usage.completion_tokens, 4)
        self.assertEqual(completed.finish_reason, "tool_calls")

    def test_invalid_json_arguments_are_rejected(self) -> None:
        with self.assertRaises(LLMProviderError):
            _to_completed(
                _Chunk(tool_calls=[{"id": "c1", "name": "x", "args": "{not json"}])
            )

    def test_non_object_arguments_are_rejected(self) -> None:
        with self.assertRaises(LLMProviderError):
            _to_completed(
                _Chunk(tool_calls=[{"id": "c1", "name": "x", "args": "[1, 2]"}])
            )

    def test_empty_completion_has_no_usage(self) -> None:
        completed = _to_completed(None)

        self.assertEqual(completed.tool_calls, ())
        self.assertIsNone(completed.token_usage)

    def test_token_usage_none_when_empty(self) -> None:
        self.assertIsNone(_to_token_usage(None))
        self.assertIsNone(_to_token_usage({}))
        self.assertIsNone(_to_token_usage({"input_tokens": 0, "output_tokens": 0}))


class LangChainToolSpecTests(unittest.TestCase):
    def test_builds_openai_function_spec(self) -> None:
        capability = CAPABILITY_REGISTRY["find_veterinarians"]

        specs = _to_tool_specs([capability])

        self.assertEqual(specs[0]["type"], "function")
        self.assertEqual(specs[0]["function"]["name"], "find_veterinarians")
        self.assertEqual(
            specs[0]["function"]["parameters"], capability.parameters_schema
        )

    def test_final_response_schema_uses_supported_formats(self) -> None:
        url_schema = FINAL_RESPONSE_SCHEMA.schema["properties"]["sources"]["items"][
            "properties"
        ]["url"]

        self.assertEqual(url_schema["type"], "string")
        self.assertNotIn("format", url_schema)


class _FakeChatOpenAI:
    """Minimal stand-in for ``ChatOpenAI`` that replays chunks."""

    def __init__(self, chunks) -> None:
        self.chunks = list(chunks)
        self.bound_tools = None
        self.strict = None
        self.received_messages = None

    def bind_tools(self, tools, strict=False):
        self.bound_tools = tools
        self.strict = strict
        return self

    async def astream(self, messages):
        self.received_messages = messages
        for chunk in self.chunks:
            yield chunk


class _FailingChatOpenAI:
    async def astream(self, messages):
        raise RuntimeError("network down")
        yield  # pragma: no cover


class LangChainAdapterStreamTests(unittest.IsolatedAsyncioTestCase):
    def _profile(self) -> AgentProfile:
        return AgentProfile(
            name="adoption-agent",
            system_prompt="Eres un asistente.",
            model_name="gpt-4o",
        )

    async def test_stream_emits_deltas_and_completed_tool_calls(self) -> None:
        chunks = [
            AIMessageChunk(content="Hola"),
            AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {
                        "name": "find_veterinarians",
                        "args": '{"radius_meters": 1000,',
                        "id": "call_1",
                        "index": 0,
                    }
                ],
            ),
            AIMessageChunk(
                content="",
                tool_call_chunks=[
                    {
                        "name": None,
                        "args": ' "limit": 3, "open_now": null}',
                        "id": None,
                        "index": 0,
                    }
                ],
                usage_metadata={
                    "input_tokens": 7,
                    "output_tokens": 3,
                    "total_tokens": 10,
                },
            ),
        ]
        fake_model = _FakeChatOpenAI(chunks)
        adapter = LangChainOpenAIAdapter(api_key="sk-test")
        messages = [Message(sequence_number=1, role=Role.USER, content="Busca")]
        tools = [CAPABILITY_REGISTRY["find_veterinarians"]]

        with patch.object(adapter_module, "ChatOpenAI", return_value=fake_model):
            events = [
                event
                async for event in adapter.stream(
                    profile=self._profile(), messages=messages, tools=tools
                )
            ]

        self.assertEqual(
            [type(event).__name__ for event in events],
            ["LLMTextDelta", "LLMStreamCompleted"],
        )
        self.assertEqual(events[0].text, "Hola")
        completed = events[-1]
        self.assertEqual(len(completed.tool_calls), 1)
        self.assertEqual(completed.tool_calls[0].tool_name, "find_veterinarians")
        self.assertEqual(
            completed.tool_calls[0].arguments,
            {"radius_meters": 1000, "limit": 3, "open_now": None},
        )
        self.assertIsNotNone(completed.token_usage)
        self.assertEqual(completed.token_usage.prompt_tokens, 7)
        self.assertEqual(fake_model.strict, True)
        self.assertEqual(
            fake_model.bound_tools[0]["function"]["name"], "find_veterinarians"
        )
        self.assertIsInstance(fake_model.received_messages[0], HumanMessage)

    async def test_stream_without_tools_does_not_bind(self) -> None:
        fake_model = _FakeChatOpenAI([AIMessageChunk(content="Hola")])
        adapter = LangChainOpenAIAdapter(api_key="sk-test")

        with patch.object(adapter_module, "ChatOpenAI", return_value=fake_model):
            events = [
                event
                async for event in adapter.stream(
                    profile=self._profile(),
                    messages=[Message(sequence_number=1, role=Role.USER, content="Hola")],
                    tools=[],
                )
            ]

        self.assertEqual(len(events), 2)
        self.assertIsNone(fake_model.bound_tools)

    async def test_structured_final_response_is_validated(self) -> None:
        fake_model = _FakeChatOpenAI(
            [
                AIMessageChunk(
                    content=(
                        '{"answer":"Respuesta final.","sources":'
                        '[{"title":"Google Maps","url":"https://maps.google.com/x"}]}'
                    )
                )
            ]
        )
        adapter = LangChainOpenAIAdapter(api_key="sk-test")

        with patch.object(
            adapter_module, "ChatOpenAI", return_value=fake_model
        ) as chat_openai:
            events = [
                event
                async for event in adapter.stream(
                    profile=self._profile(),
                    messages=[
                        Message(sequence_number=1, role=Role.USER, content="Hola")
                    ],
                    tools=[],
                    response_schema=FINAL_RESPONSE_SCHEMA,
                )
            ]

        self.assertEqual(events[0].text, "Respuesta final.")
        self.assertEqual(
            events[-1].structured_output["sources"][0]["url"],
            "https://maps.google.com/x",
        )
        model_options = chat_openai.call_args.kwargs
        self.assertNotIn("response_format", model_options)
        self.assertEqual(
            model_options["model_kwargs"]["response_format"]["json_schema"]["name"],
            "final_answer",
        )

    async def test_structured_final_response_rejects_invalid_schema(self) -> None:
        fake_model = _FakeChatOpenAI(
            [AIMessageChunk(content='{"answer":"Sin fuentes"}')]
        )
        adapter = LangChainOpenAIAdapter(api_key="sk-test")

        with patch.object(adapter_module, "ChatOpenAI", return_value=fake_model):
            with self.assertRaises(LLMProviderError):
                _ = [
                    event
                    async for event in adapter.stream(
                        profile=self._profile(),
                        messages=[
                            Message(
                                sequence_number=1,
                                role=Role.USER,
                                content="Hola",
                            )
                        ],
                        tools=[],
                        response_schema=FINAL_RESPONSE_SCHEMA,
                    )
                ]

    async def test_provider_failure_is_wrapped(self) -> None:
        adapter = LangChainOpenAIAdapter(api_key="sk-test")

        with patch.object(
            adapter_module, "ChatOpenAI", return_value=_FailingChatOpenAI()
        ):
            with self.assertRaises(LLMProviderError):
                _ = [
                    event
                    async for event in adapter.stream(
                        profile=self._profile(),
                        messages=[
                            Message(sequence_number=1, role=Role.USER, content="Hola")
                        ],
                        tools=[],
                    )
                ]


if __name__ == "__main__":
    unittest.main()
