import uuid
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from pydantic import BaseModel

from app.agents.registry import AgentRegistry
from app.api.deps import CurrentUser, SessionDep
from app.models.chat import Conversation, Message
from app.modules.conversations.service import ConversationService

router = APIRouter(prefix="/conversations", tags=["conversations"])


class CreateConversationIn(BaseModel):
    agent_id: str


class ConversationOut(BaseModel):
    id: uuid.UUID
    agent_id: str
    title: str
    created_at: datetime
    updated_at: datetime

    @classmethod
    def of(cls, c: Conversation) -> "ConversationOut":
        return cls(
            id=c.id,
            agent_id=c.agent_id,
            title=c.title,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )


class ConversationListOut(BaseModel):
    items: list[ConversationOut]
    page: int
    page_size: int
    total: int


class MessageOut(BaseModel):
    id: uuid.UUID
    seq: int
    role: str
    parts: list[dict[str, Any]]
    run_id: uuid.UUID | None
    created_at: datetime

    @classmethod
    def of(cls, m: Message) -> "MessageOut":
        return cls(
            id=m.id, seq=m.seq, role=m.role, parts=m.parts, run_id=m.run_id, created_at=m.created_at
        )


class ConversationDetailOut(ConversationOut):
    messages: list[MessageOut]


@router.post("", status_code=201)
async def create_conversation(
    body: CreateConversationIn, request: Request, user: CurrentUser, session: SessionDep
) -> ConversationOut:
    registry: AgentRegistry = request.app.state.agent_registry
    agent = registry.get(body.agent_id)  # 404 agent_not_found
    conversation = await ConversationService(session).create(user.id, agent.id)
    await session.commit()
    return ConversationOut.of(conversation)


@router.get("")
async def list_conversations(
    user: CurrentUser,
    session: SessionDep,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> ConversationListOut:
    items, total = await ConversationService(session).list_for_user(user.id, page, page_size)
    return ConversationListOut(
        items=[ConversationOut.of(c) for c in items], page=page, page_size=page_size, total=total
    )


@router.get("/{conversation_id}")
async def get_conversation(
    conversation_id: uuid.UUID, user: CurrentUser, session: SessionDep
) -> ConversationDetailOut:
    service = ConversationService(session)
    conversation = await service.get_owned(user.id, conversation_id)
    messages = await service.messages(conversation.id)
    return ConversationDetailOut(
        **ConversationOut.of(conversation).model_dump(),
        messages=[MessageOut.of(m) for m in messages],
    )
