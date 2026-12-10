"""Session-scoped factories used by the application layer.

The FastAPI dependency system closes ``yield`` dependencies before a
``StreamingResponse`` body is consumed, so the orchestrator cannot receive an
already-open ``UnitOfWork``. Instead it receives a *factory* that opens a
session on demand and keeps it alive for the duration of the stream. The same
session backs both the unit of work and the tool executor, preserving the
one-transaction-per-turn design.
"""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from dataclasses import dataclass
from typing import Protocol

from app.domain import ToolExecutorPort, UnitOfWork


class UnitOfWorkFactory(Protocol):
    """Callable that opens a transactional scope and closes its session."""

    def __call__(self) -> AbstractAsyncContextManager[UnitOfWork]:
        """Return an async context manager yielding a fresh unit of work."""
        ...


@dataclass(frozen=True)
class TurnScope:
    """The collaborators that share one request-scoped database session."""

    unit_of_work: UnitOfWork
    tool_executor: ToolExecutorPort


class TurnScopeFactory(Protocol):
    """Callable that opens a turn scope and closes its session when done."""

    def __call__(self) -> AbstractAsyncContextManager[TurnScope]:
        """Return an async context manager yielding a fresh turn scope."""
        ...
