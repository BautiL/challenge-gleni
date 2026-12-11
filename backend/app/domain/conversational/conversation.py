"""Conversation aggregate: messages, adopter context and rolling summary."""

from dataclasses import dataclass, field, replace

from ..adoption.context import AdopterContext, GeoLocation, HouseholdProfile
from ..enums import ConversationStatus
from .message import Message


@dataclass
class Conversation:
    """The unit of consistency for a chat session with one adopter."""

    user_id: int
    agent_profile_id: int
    id: int | None = None
    status: ConversationStatus = ConversationStatus.ACTIVE
    rolling_summary: str | None = None
    adopter_context: AdopterContext = field(default_factory=AdopterContext)
    messages: list[Message] = field(default_factory=list)

    def add_message(self, message: Message) -> None:
        """Append a message, enforcing a strictly increasing sequence number."""
        expected = self.next_sequence_number()
        if message.sequence_number != expected:
            raise ValueError(
                f"message sequence_number must be {expected}, got {message.sequence_number}"
            )
        self.messages.append(message)

    def next_sequence_number(self) -> int:
        """Return the sequence number the next appended message must use."""
        if not self.messages:
            return 1
        return max(message.sequence_number for message in self.messages) + 1

    def update_location(self, location: GeoLocation) -> None:
        self.adopter_context = replace(self.adopter_context, location=location)

    def update_household(self, profile: HouseholdProfile) -> None:
        self.adopter_context = replace(
            self.adopter_context,
            household=profile,
        )

    def update_summary(self, summary: str | None) -> None:
        self.rolling_summary = summary
