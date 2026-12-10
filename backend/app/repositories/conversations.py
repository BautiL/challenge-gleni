"""SQLAlchemy implementation of the ``ConversationRepository`` port."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.domain import Conversation
from app.domain.exceptions import ConversationNotFoundError
from app.domain.ports import ConversationRepository
from app.repositories.mappers import ConversationMapper, MessageMapper
from app.repositories.models import ConversationModel, MessageModel


class SqlAlchemyConversationRepository:
    """Concrete conversation repository backed by PostgreSQL (async SQLAlchemy)."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def save(self, conversation: Conversation) -> None:
        """Persist a conversation together with its messages.

        Only ``add``/``flush`` are used: the surrounding unit of work owns the
        transaction (no ``commit`` here). Generated identifiers are written
        back into the domain objects so the caller can build a response
        without reloading the aggregate.
        """
        conversation_model = ConversationMapper.to_model(conversation)
        self.session.add(conversation_model)
        await self.session.flush()
        if conversation_model.id is not None:
            conversation.id = conversation_model.id
        messages_by_sequence = {
            message_model.sequence_number: message_model
            for message_model in conversation_model.messages
        }
        for message in conversation.messages:
            message_model = messages_by_sequence.get(message.sequence_number)
            if message_model is None:
                continue
            message.id = message_model.id
            invocations_by_call_id = {
                invocation_model.tool_call_id: invocation_model
                for invocation_model in message_model.tool_invocations
            }
            for invocation in message.tool_invocations:
                invocation_model = invocations_by_call_id.get(invocation.tool_call_id)
                if invocation_model is not None:
                    invocation.id = invocation_model.id

    async def update(self, conversation: Conversation) -> None:
        """Persist changes to an existing conversation, appending new messages.

        New messages and tool invocations are inserted; existing ones are
        updated in place. Generated identifiers are written back into the
        domain objects so later transactions do not duplicate rows.
        """
        if conversation.id is None:
            raise ValueError("Cannot update a conversation without an identifier")

        result = await self.session.execute(
            select(ConversationModel)
            .where(ConversationModel.id == conversation.id)
            .options(
                selectinload(ConversationModel.messages).selectinload(MessageModel.tool_invocations)
            )
        )
        conversation_model = result.scalar_one_or_none()
        if conversation_model is None:
            raise ConversationNotFoundError(conversation.id)

        conversation_model.status = conversation.status
        conversation_model.rolling_summary = conversation.rolling_summary
        conversation_model.adopter_context = ConversationMapper.context_to_dict(
            conversation.adopter_context
        )
        # Appending messages does not dirty any conversation scalar, so force
        # ``updated_at`` to reflect the turn for ``find_by_user_id`` ordering.
        conversation_model.updated_at = datetime.now(UTC)

        messages_by_sequence = {
            message_model.sequence_number: message_model
            for message_model in conversation_model.messages
        }
        for message in conversation.messages:
            message_model = messages_by_sequence.get(message.sequence_number)
            if message_model is None:
                message_model = MessageMapper.to_model(message)
                conversation_model.messages.append(message_model)
                messages_by_sequence[message.sequence_number] = message_model
            else:
                MessageMapper.apply_to_model(message, message_model)

        await self.session.flush()

        for message in conversation.messages:
            message_model = messages_by_sequence[message.sequence_number]
            message.id = message_model.id
            invocations_by_call_id = {
                invocation_model.tool_call_id: invocation_model
                for invocation_model in message_model.tool_invocations
            }
            for tool_invocation in message.tool_invocations:
                invocation_model = invocations_by_call_id.get(tool_invocation.tool_call_id)
                if invocation_model is not None:
                    tool_invocation.id = invocation_model.id

    async def find_by_id(self, conversation_id: int) -> Conversation | None:
        """Load a conversation with its messages (and tool invocations) by id."""
        result = await self.session.execute(
            select(ConversationModel)
            .where(ConversationModel.id == conversation_id)
            .options(
                selectinload(ConversationModel.messages).selectinload(MessageModel.tool_invocations)
            )
        )
        conversation_model = result.scalar_one_or_none()
        if conversation_model is None:
            return None
        return ConversationMapper.to_domain(conversation_model)

    async def find_by_user_id(self, user_id: int) -> list[Conversation]:
        """Load the conversations of a user, most recent first."""
        result = await self.session.execute(
            select(ConversationModel)
            .where(ConversationModel.user_id == user_id)
            .options(
                selectinload(ConversationModel.messages).selectinload(MessageModel.tool_invocations)
            )
            .order_by(ConversationModel.updated_at.desc(), ConversationModel.id.desc())
        )
        return [ConversationMapper.to_domain(model) for model in result.scalars().all()]
