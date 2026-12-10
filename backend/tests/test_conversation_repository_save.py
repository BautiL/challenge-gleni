"""Identifier write-back contract of the SQLAlchemy conversation repository."""

from __future__ import annotations

import unittest
from typing import Any

from app.domain import Conversation, Message, Role, ToolInvocation
from app.repositories.conversations import SqlAlchemyConversationRepository


class _FakeSession:
    """Minimal async session double that assigns identifiers on flush."""

    def __init__(self) -> None:
        self.added: Any = None

    def add(self, model: Any) -> None:
        self.added = model

    async def flush(self) -> None:
        self.added.id = 42
        for message_index, message_model in enumerate(self.added.messages, start=1):
            message_model.id = 100 + message_index
            for invocation_index, invocation_model in enumerate(
                message_model.tool_invocations, start=1
            ):
                invocation_model.id = 200 + invocation_index


class ConversationRepositorySaveTests(unittest.IsolatedAsyncioTestCase):
    async def test_save_writes_generated_ids_back(self) -> None:
        conversation = Conversation(user_id=1, agent_profile_id=2)
        conversation.add_message(
            Message(sequence_number=1, role=Role.USER, content="Hola")
        )
        conversation.add_message(
            Message(
                sequence_number=2,
                role=Role.ASSISTANT,
                content=None,
                tool_invocations=[
                    ToolInvocation(
                        tool_call_id="call_1",
                        tool_name="find_adoption_centers",
                        arguments={},
                    )
                ],
            )
        )
        session = _FakeSession()
        repository = SqlAlchemyConversationRepository(session)  # type: ignore[arg-type]

        await repository.save(conversation)

        self.assertEqual(conversation.id, 42)
        self.assertEqual(
            [message.id for message in conversation.messages], [101, 102]
        )
        self.assertEqual(conversation.messages[1].tool_invocations[0].id, 201)


if __name__ == "__main__":
    unittest.main()
