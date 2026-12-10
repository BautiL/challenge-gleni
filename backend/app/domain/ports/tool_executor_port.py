"""Port for executing the tool calls requested by the model."""

from typing import Protocol

from ..conversational.tool_execution import ToolExecutionContext, ToolExecutionResult
from ..conversational.tools import ToolInvocation


class ToolExecutorPort(Protocol):
    """Outbound port implemented by the pet adoption tool executor."""

    async def execute(
        self,
        invocation: ToolInvocation,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        """Execute ``invocation`` using session-derived ``context``.

        Implementations must not raise for expected failures: they return a
        ``ToolExecutionResult`` with ``succeeded=False`` and a structured error.
        """
        ...
