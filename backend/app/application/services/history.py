"""History trimming policy applied before every LLM invocation."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.domain import Message, Role


@dataclass(frozen=True)
class HistoryPolicy:
    """Keep the most recent messages without splitting a tool-call group.

    A ``TOOL`` message is only meaningful together with the ``ASSISTANT``
    message that requested the call, so the window is extended backwards until
    it no longer starts with an orphan tool result.
    """

    max_messages: int = 20

    def __post_init__(self) -> None:
        if self.max_messages < 1:
            raise ValueError(f"max_messages must be at least 1, got {self.max_messages}")

    def trim(self, messages: Sequence[Message]) -> list[Message]:
        """Return the tail of ``messages`` that fits the window.

        Two invariants are preserved so the model never receives an invalid
        tool sequence:

        * the window does not start with an orphan ``TOOL`` message;
        * it does not end with an ``ASSISTANT`` tool call whose ``TOOL``
          results were never persisted (e.g. a cancelled turn).
        """
        if len(messages) <= self.max_messages:
            trimmed = list(messages)
        else:
            start = len(messages) - self.max_messages
            while start > 0 and messages[start].role == Role.TOOL:
                start -= 1
            trimmed = list(messages[start:])

        while (
            trimmed
            and trimmed[-1].role == Role.ASSISTANT
            and trimmed[-1].tool_invocations
        ):
            trimmed.pop()
        return trimmed
