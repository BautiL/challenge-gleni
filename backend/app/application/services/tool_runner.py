"""Execute tool invocations for one conversation turn."""

from __future__ import annotations

import asyncio

from app.domain import (
    Conversation,
    Message,
    ToolExecutionContext,
    ToolExecutionResult,
    ToolExecutorPort,
    ToolInvocation,
)


class ToolRunner:
    """Run requested tools concurrently while preserving call order."""

    @staticmethod
    async def execute(
        tool_executor: ToolExecutorPort,
        assistant: Message,
        conversation: Conversation,
    ) -> list[tuple[ToolInvocation, ToolExecutionResult]]:
        context = ToolExecutionContext(
            location=conversation.adopter_context.location,
            household=conversation.adopter_context.household,
        )
        invocations = assistant.tool_invocations
        results = await asyncio.gather(
            *(
                ToolRunner.execute_one(tool_executor, invocation, context)
                for invocation in invocations
            )
        )
        return list(zip(invocations, results, strict=True))

    @staticmethod
    async def execute_one(
        tool_executor: ToolExecutorPort,
        invocation: ToolInvocation,
        context: ToolExecutionContext,
    ) -> ToolExecutionResult:
        try:
            return await tool_executor.execute(invocation, context)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            return ToolExecutionResult.failure(
                "TOOL_EXECUTION_ERROR",
                str(exc) or f"La herramienta '{invocation.tool_name}' falló.",
            )
