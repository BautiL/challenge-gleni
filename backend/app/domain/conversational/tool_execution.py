"""Types exchanged between the orchestrator and a tool executor adapter."""

from dataclasses import dataclass, field
from typing import Any

from ..adoption.context import GeoLocation, HouseholdProfile


@dataclass(frozen=True)
class ToolExecutionContext:
    """Session-derived data injected deterministically into every tool call.

    Exact coordinates stay out of the model context. Selected household fields
    are also summarized in the system prompt for compatibility recommendations.
    """

    location: GeoLocation | None = None
    household: HouseholdProfile | None = None


@dataclass(frozen=True)
class ToolExecutionResult:
    """Outcome of one tool execution, ready to become a ``TOOL`` message."""

    succeeded: bool
    output: dict[str, Any] = field(default_factory=dict)
    latency_ms: int = 0

    @classmethod
    def failure(cls, error: str, message: str, latency_ms: int = 0) -> "ToolExecutionResult":
        """Build a failed result with the structured error payload expected by tools."""
        return cls(
            succeeded=False,
            output={"error": error, "message": message},
            latency_ms=latency_ms,
        )
