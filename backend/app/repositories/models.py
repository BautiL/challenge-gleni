"""SQLAlchemy ORM models mapped to the PostgreSQL schema (Supabase).

``*Model`` classes are persistence details: they never leak outside this module
and are always translated to domain entities through the mappers.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class ConversationModel(Base):
    """Aggregate root: adopter context (JSONB) plus ordered messages."""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    agent_profile_id: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    rolling_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    adopter_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    messages: Mapped[list["MessageModel"]] = relationship(
        "MessageModel",
        back_populates="conversation",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="MessageModel.sequence_number",
    )

    def __repr__(self) -> str:
        return (
            f"ConversationModel(id={self.id}, user_id={self.user_id}, "
            f"agent_profile_id={self.agent_profile_id}, status={self.status})"
        )


class MessageModel(Base):
    """A single conversation turn; token usage is embedded in dedicated columns."""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[int] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    sequence_number: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str | None] = mapped_column(Text, nullable=True)
    tool_call_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    completion_tokens: Mapped[int | None] = mapped_column(Integer, nullable=True)
    estimated_cost: Mapped[Decimal | None] = mapped_column(Numeric(18, 4), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    tool_invocations: Mapped[list["ToolInvocationModel"]] = relationship(
        "ToolInvocationModel",
        back_populates="message",
        cascade="all, delete-orphan",
    )
    conversation: Mapped["ConversationModel"] = relationship(back_populates="messages")

    def __repr__(self) -> str:
        return (
            f"MessageModel(id={self.id}, conversation_id={self.conversation_id}, "
            f"sequence_number={self.sequence_number}, role={self.role})"
        )


class ToolInvocationModel(Base):
    """A concrete tool call performed by the agent on a message."""

    __tablename__ = "tool_invocations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    message_id: Mapped[int] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), nullable=False
    )
    tool_call_id: Mapped[str] = mapped_column(String(64), nullable=False)
    tool_name: Mapped[str] = mapped_column(String(128), nullable=False)
    arguments: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    output_payload: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)

    message: Mapped["MessageModel"] = relationship(back_populates="tool_invocations")

    def __repr__(self) -> str:
        return (
            f"ToolInvocationModel(id={self.id}, message_id={self.message_id}, "
            f"tool_name={self.tool_name}, status={self.status})"
        )


class AgentProfileModel(Base):
    """Agent configuration; capabilities are persisted as a JSONB list of names."""

    __tablename__ = "agent_profiles"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False, unique=True, index=True)
    system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    temperature: Mapped[float] = mapped_column(Float, nullable=False, default=0.7)
    capabilities: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)

    def __repr__(self) -> str:
        return (
            f"AgentProfileModel(id={self.id}, name={self.name}, model_name={self.model_name})"
        )


class SocialAdoptionAccountModel(Base):
    """Social account offering pets in adoption."""

    __tablename__ = "social_adoption_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    platform: Mapped[str] = mapped_column(String(32), nullable=False)
    handle: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(255), nullable=False)
    profile_url: Mapped[str] = mapped_column(String(512), nullable=False)
    zone: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    species_focus: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    def __repr__(self) -> str:
        return f"SocialAdoptionAccountModel(id={self.id}, platform={self.platform}, zone={self.zone})"


class CareGuidelineModel(Base):
    """Pet care knowledge: full-text searchable content."""

    __tablename__ = "care_guidelines"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    species: Mapped[str] = mapped_column(String(16), nullable=False)
    topic: Mapped[str] = mapped_column(String(255), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(255), nullable=False)

    __table_args__ = (
        Index(
            "ix_care_guidelines_fulltext",
            func.to_tsvector(text("'spanish'::regconfig"), content),
            unique=False,
            postgresql_using="gin",
        ),
    )

    def __repr__(self) -> str:
        return f"CareGuidelineModel(id={self.id}, species={self.species}, topic={self.topic})"
