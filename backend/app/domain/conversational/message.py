"""Message entity: one turn of the conversation, with optional tool activity."""

from dataclasses import dataclass, field
from datetime import UTC, datetime

from ..enums import Role
from .token_usage import TokenUsage
from .tools import ToolInvocation


@dataclass
class Message:
    """A single message in a conversation."""

    sequence_number: int
    role: Role
    id: int | None = None
    content: str | None = None
    tool_call_id: str | None = None
    token_usage: TokenUsage | None = None
    tool_invocations: list[ToolInvocation] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def has_tool_calls(self) -> bool:
        return bool(self.tool_invocations)
