"""Run lifecycle: start (validate, store, debit), and later finalisation and recovery.

Methods run inside the caller's session; `start` leaves the commit to the caller so that a
rejected submission (404/409/422/402) never persists anything.
"""

import uuid
from dataclasses import dataclass
from typing import Any

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import AgentRegistry
from app.core.errors import AppError
from app.models.chat import AgentRun
from app.models.user import User
from app.modules.conversations.service import ConversationService
from app.modules.credits.service import CreditService
from app.modules.runs.schemas import SendMessageIn

ACTIVE_STATUSES = ("pending", "running")
ACTIVE_RUN_INDEX = "ux_agent_runs_active_user"
_MAX_TEXT = 2000


class RunInProgress(AppError):
    def __init__(self) -> None:
        super().__init__(
            "run_in_progress",
            409,
            "A run is already in progress",
            "Wait for the current run to finish before starting another.",
        )


@dataclass(frozen=True, slots=True)
class StartedRun:
    run_id: uuid.UUID
    conversation_id: uuid.UUID
    agent_id: str


def _user_parts(payload: SendMessageIn, brief: dict[str, Any]) -> list[dict[str, Any]]:
    parts: list[dict[str, Any]] = []
    for part in payload.message.parts:
        text = part.get("text")
        if part.get("type") == "text" and isinstance(text, str) and text.strip():
            parts.append({"type": "text", "text": text[:_MAX_TEXT]})
    # The validated brief travels with the message so a follow-up run can prefill from it.
    parts.append({"type": "data-brief", "data": brief})
    return parts


class RunService:
    def __init__(self, session: AsyncSession, registry: AgentRegistry) -> None:
        self.session = session
        self.registry = registry

    async def start(
        self, user: User, conversation_id: uuid.UUID, payload: SendMessageIn
    ) -> StartedRun:
        conversations = ConversationService(self.session)
        conversation = await conversations.get_owned(user.id, conversation_id, lock=True)
        agent = self.registry.get(conversation.agent_id)
        try:
            brief = agent.input_model.model_validate(payload.input)
        except ValidationError as exc:
            raise RequestValidationError(
                [{**e, "loc": ("body", "input", *e["loc"])} for e in exc.errors()]
            ) from None
        brief_data: dict[str, Any] = brief.model_dump(mode="json")

        active = (
            await self.session.execute(
                select(AgentRun.id).where(
                    AgentRun.user_id == user.id, AgentRun.status.in_(ACTIVE_STATUSES)
                )
            )
        ).first()
        if active is not None:
            raise RunInProgress()

        run = AgentRun(
            user_id=user.id,
            conversation_id=conversation.id,
            agent_id=agent.id,
            status="running",
            input=brief_data,
        )
        self.session.add(run)
        try:
            await self.session.flush()
        except IntegrityError as exc:
            await self.session.rollback()
            if ACTIVE_RUN_INDEX in str(exc.orig):
                raise RunInProgress() from None
            raise

        await CreditService(self.session).debit_for_run(user.id, run.id, agent.credit_cost)
        role_title = str(brief_data.get("role_title", ""))
        company_name = str(brief_data.get("company_name", ""))
        if role_title and company_name:
            await conversations.apply_first_brief_title(conversation, role_title, company_name)
        await conversations.append_message(
            conversation, "user", _user_parts(payload, brief_data), run_id=run.id
        )
        return StartedRun(run_id=run.id, conversation_id=conversation.id, agent_id=agent.id)
