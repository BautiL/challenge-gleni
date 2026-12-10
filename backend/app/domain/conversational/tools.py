"""Tool capabilities the agent may use, and the invocations it performs."""

from dataclasses import dataclass, field
from typing import Any, Iterable

from ..enums import Scope, ToolInvocationStatus


@dataclass(frozen=True)
class ToolCapability:
    """A tool the agent can enable, gated by scopes and optionally by user approval."""

    name: str
    description: str
    parameters_schema: dict[str, Any] = field(default_factory=dict)
    required_scopes: frozenset[Scope] = frozenset()
    requires_user_approval: bool = False

    def is_authorized(self, user_scopes: Iterable[Scope]) -> bool:
        """Whether ``user_scopes`` grant every scope this capability requires."""
        return self.required_scopes.issubset(user_scopes)


@dataclass
class ToolInvocation:
    """One concrete call of a tool capability, with its lifecycle and result."""

    tool_call_id: str
    tool_name: str
    arguments: dict[str, Any]
    id: int | None = None
    status: ToolInvocationStatus = ToolInvocationStatus.PENDING
    capability: ToolCapability | None = None
    output_payload: dict[str, Any] | None = None
    latency_ms: int | None = None

    def approve(self) -> None:
        self.status = ToolInvocationStatus.APPROVED

    def reject(self) -> None:
        self.status = ToolInvocationStatus.REJECTED

    def complete(self, output: dict[str, Any], latency_ms: int) -> None:
        self.status = ToolInvocationStatus.EXECUTED
        self.output_payload = output
        self.latency_ms = latency_ms

    def fail(self, error_payload: dict[str, Any], latency_ms: int) -> None:
        self.status = ToolInvocationStatus.FAILED
        self.output_payload = error_payload
        self.latency_ms = latency_ms
