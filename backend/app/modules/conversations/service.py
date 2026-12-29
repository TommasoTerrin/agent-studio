"""Conversations and their ordered, immutable messages. The caller owns the transaction."""

import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import HIDDEN_AGENTS
from app.core.errors import NotFoundError
from app.models.chat import Conversation, Message

TITLE_MAX_LENGTH = 120
DEFAULT_TITLE = "New screening"


def conversation_not_found() -> NotFoundError:
    return NotFoundError(title="Conversation not found")


class ConversationService:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(self, user_id: uuid.UUID, agent_id: str) -> Conversation:
        conversation = Conversation(user_id=user_id, agent_id=agent_id, title=DEFAULT_TITLE)
        self.session.add(conversation)
        await self.session.flush()
        await self.session.refresh(conversation)
        return conversation

    async def list_for_user(
        self,
        user_id: uuid.UUID,
        page: int = 1,
        page_size: int = 20,
        exclude_agent_ids: Sequence[str] = (),
    ) -> tuple[list[Conversation], int]:
        """The caller's conversations, newest first; `exclude_agent_ids` leaves agents out."""
        conditions = [Conversation.user_id == user_id, Conversation.agent_id.not_in(HIDDEN_AGENTS)]
        if exclude_agent_ids:
            conditions.append(Conversation.agent_id.not_in(list(exclude_agent_ids)))
        total = (
            await self.session.execute(
                select(func.count()).select_from(Conversation).where(*conditions)
            )
        ).scalar_one()
        rows = (
            await self.session.execute(
                select(Conversation)
                .where(*conditions)
                .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
                .limit(page_size)
                .offset((page - 1) * page_size)
            )
        ).scalars()
        return list(rows), int(total)

    async def get_or_create_for_agent(self, user_id: uuid.UUID, agent_id: str) -> Conversation:
        """The user's one conversation for an agent (the hidden cv-editor conversation)."""
        conversation = (
            await self.session.execute(
                select(Conversation)
                .where(Conversation.user_id == user_id, Conversation.agent_id == agent_id)
                .order_by(Conversation.created_at.asc(), Conversation.id.asc())
                .limit(1)
            )
        ).scalar_one_or_none()
        if conversation is None:
            conversation = await self.create(user_id, agent_id)
        return conversation

    async def get_owned(
        self, user_id: uuid.UUID, conversation_id: uuid.UUID, *, lock: bool = False
    ) -> Conversation:
        """The caller's conversation; another user's (or a missing) one is a 404."""
        statement = select(Conversation).where(
            Conversation.id == conversation_id, Conversation.user_id == user_id
        )
        if lock:
            statement = statement.with_for_update()
        conversation = (await self.session.execute(statement)).scalar_one_or_none()
        if conversation is None:
            raise conversation_not_found()
        return conversation

    async def messages(self, conversation_id: uuid.UUID) -> list[Message]:
        rows = (
            await self.session.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.seq)
            )
        ).scalars()
        return list(rows)

    async def append_message(
        self,
        conversation: Conversation,
        role: str,
        parts: list[dict[str, Any]],
        run_id: uuid.UUID | None = None,
    ) -> Message:
        """Append with the next sequence number and touch `updated_at`.

        Locks the conversation row so concurrent appends cannot pick the same `seq`.
        """
        await self.session.execute(
            select(Conversation.id).where(Conversation.id == conversation.id).with_for_update()
        )
        last = (
            await self.session.execute(
                select(func.coalesce(func.max(Message.seq), 0)).where(
                    Message.conversation_id == conversation.id
                )
            )
        ).scalar_one()
        message = Message(
            conversation_id=conversation.id,
            seq=int(last) + 1,
            role=role,
            parts=parts,
            run_id=run_id,
        )
        self.session.add(message)
        conversation.updated_at = func.now()  # pyright: ignore[reportAttributeAccessIssue]
        await self.session.flush()
        await self.session.refresh(conversation)
        return message

    async def apply_first_title(self, conversation: Conversation, title: str) -> None:
        """Set the title from the first input; later inputs never rename the conversation."""
        count = (
            await self.session.execute(
                select(func.count())
                .select_from(Message)
                .where(Message.conversation_id == conversation.id)
            )
        ).scalar_one()
        if count == 0:
            conversation.title = title[:TITLE_MAX_LENGTH]
            await self.session.flush()
