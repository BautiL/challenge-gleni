"""Token accounting for a single message."""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class TokenUsage:
    """Tokens consumed by an LLM call and the estimated cost in the billing currency."""

    prompt_tokens: int
    completion_tokens: int
    estimated_cost: Decimal = Decimal("0")

    def __post_init__(self) -> None:
        if self.prompt_tokens < 0 or self.completion_tokens < 0:
            raise ValueError("token counts cannot be negative")
        if self.estimated_cost < 0:
            raise ValueError(f"estimated_cost cannot be negative, got {self.estimated_cost}")

    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens
