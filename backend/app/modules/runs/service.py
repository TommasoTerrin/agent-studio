"""Run lifecycle: start (validate, store, debit), and later finalisation and recovery.

Methods run inside the caller's session; `start` leaves the commit to the caller so that a
rejected submission (404/409/422/402) never persists anything.
"""

import asyncio
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import (
    AgentDefinition,
    AgentRegistry,
    AgentResult,
    InvalidSourceRun,
    SourceRun,
)
from app.agents.screening.inputs import KIND_TAGS
from app.core.errors import AppError, NotFoundError
from app.models.chat import AgentRun, Artifact
from app.models.credits import CreditTransaction
from app.models.user import User
from app.modules.artifacts.service import ArtifactService, artifact_filename
from app.modules.artifacts.storage import ArtifactStorage
from app.modules.conversations.service import ConversationService
from app.modules.credits.service import CreditService
from app.modules.runs.schemas import SendMessageIn
from app.modules.runs.texts import failure_text

ACTIVE_STATUSES = ("pending", "running")
ACTIVE_RUN_INDEX = "ux_agent_runs_active_user"
INTERRUPTED_CODE = "run_interrupted"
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


@dataclass(frozen=True, slots=True)
class Failed:
    """Outcome of failing a run: whether the run had charged a credit."""

    charged: bool


@dataclass(frozen=True, slots=True)
class Completed:
    """Outcome of completing a run: its artifact, if any, and the data parts to publish."""

    artifact: Artifact | None
    parts: list[dict[str, Any]]


def _drop_kind_tag(loc: Sequence[int | str]) -> tuple[int | str, ...]:
    """Errors of the tagged input union start with the kind tag; report the field path alone."""
    return tuple(loc[1:]) if loc and loc[0] in KIND_TAGS else tuple(loc)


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
                [{**e, "loc": ("body", "input", *_drop_kind_tag(e["loc"]))} for e in exc.errors()]
            ) from None
        brief_data: dict[str, Any] = brief.model_dump(mode="json")

        # Admin gate first: a non-administrator must not learn whether the input is acceptable.
        if agent.requires_admin(brief) and user.role != "admin":
            raise NotFoundError()
        agent.check_input(brief)
        await self._check_source(agent, brief, user.id, conversation.id)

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

        await CreditService(self.session).debit_for_run(
            user.id, run.id, agent.credit_cost_for(brief)
        )
        await conversations.apply_first_title(conversation, agent.conversation_title(brief))
        await conversations.append_message(
            conversation, "user", _user_parts(payload, brief_data), run_id=run.id
        )
        return StartedRun(run_id=run.id, conversation_id=conversation.id, agent_id=agent.id)

    async def _check_source(
        self,
        agent: AgentDefinition,
        brief: BaseModel,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> None:
        """Resolve the run an input references as its source (owner, conversation, kind)."""
        source_run_id = agent.source_run_id(brief)
        if source_run_id is None:
            return
        source = (
            await self.session.execute(
                select(AgentRun).where(
                    AgentRun.id == source_run_id,
                    AgentRun.user_id == user_id,
                    AgentRun.conversation_id == conversation_id,
                )
            )
        ).scalar_one_or_none()
        if source is None:
            raise AppError(
                "source_run_not_found",
                404,
                "Source run not found",
                "The run this input refers to is not in this conversation.",
            )
        if source.status != "succeeded" or source.output is None:
            raise InvalidSourceRun("The source run has not succeeded.")
        agent.check_source(
            brief, SourceRun(run_id=str(source.id), input=source.input, output=source.output)
        )

    # ---- finalisation (own session and transaction per call; the caller commits) ----

    async def complete_success(
        self, run_id: uuid.UUID, result: AgentResult, storage: ArtifactStorage
    ) -> Completed | None:
        """Mark the run succeeded, store its artifact and append the assistant message.

        Returns None (and writes nothing) when the run is no longer active, e.g. because
        recovery already failed and refunded it.
        """
        run = await self._lock_active(run_id)
        if run is None:
            return None
        artifact: Artifact | None = None
        if result.artifact is not None:
            artifact = await ArtifactService(self.session, storage).create(
                user_id=run.user_id,
                run_id=run.id,
                data=result.artifact.data,
                mime_type=result.artifact.mime,
                title=result.artifact.title,
                filename=artifact_filename(result.artifact.filename_hint),
            )
        data_parts = [{"type": f"data-{part.name}", "data": part.data} for part in result.parts]
        try:
            run.status = "succeeded"
            run.output = result.output.model_dump(mode="json")
            run.model = result.model_name
            run.usage = dict(result.usage)
            run.ended_at = func.now()  # pyright: ignore[reportAttributeAccessIssue]
            parts: list[dict[str, Any]] = []
            if result.summary:
                parts.append({"type": "text", "text": result.summary})
            parts.extend(data_parts)
            if artifact is not None:
                parts.append({"type": "data-artifact", "data": artifact_part(artifact)})
            conversations = ConversationService(self.session)
            conversation = await conversations.get_owned(run.user_id, run.conversation_id)
            await conversations.append_message(conversation, "assistant", parts, run_id=run.id)
        except BaseException:
            if artifact is not None:
                await asyncio.to_thread(storage.delete, artifact.storage_key)
            raise
        return Completed(artifact=artifact, parts=data_parts)

    async def fail(self, run_id: uuid.UUID, code: str, message: str) -> Failed | None:
        """Mark the run failed, refund its debit and append a failure message, exactly once.

        Returns None (and writes nothing) when the run is not active any more, so running the
        failure path twice (executor + recovery) yields one refund and one message.
        """
        run = await self._lock_active(run_id)
        if run is None:
            return None
        run.status = "failed"
        run.error_code = code
        run.error_message = message[:500]
        run.ended_at = func.now()  # pyright: ignore[reportAttributeAccessIssue]
        await self.session.flush()
        debit = (
            await self.session.execute(
                select(CreditTransaction.id).where(
                    CreditTransaction.idempotency_key == f"run:{run_id}:debit"
                )
            )
        ).scalar_one_or_none()
        await CreditService(self.session).refund_run(run.id)
        conversations = ConversationService(self.session)
        conversation = await conversations.get_owned(run.user_id, run.conversation_id)
        text = failure_text(message, code, charged=debit is not None)
        await conversations.append_message(
            conversation, "assistant", [{"type": "text", "text": text}], run_id=run.id
        )
        return Failed(charged=debit is not None)

    async def recover_interrupted(self) -> int:
        """Fail and refund every run left active by a crash; returns how many were recovered.

        Commits after each run so one bad row cannot undo the others; safe to run repeatedly.
        """
        run_ids = list(
            (
                await self.session.execute(
                    select(AgentRun.id).where(AgentRun.status.in_(ACTIVE_STATUSES))
                )
            ).scalars()
        )
        recovered = 0
        for run_id in run_ids:
            if (
                await self.fail(
                    run_id, INTERRUPTED_CODE, "The run was interrupted by a server restart."
                )
                is not None
            ):
                recovered += 1
            await self.session.commit()
        return recovered

    async def _lock_active(self, run_id: uuid.UUID) -> AgentRun | None:
        return (
            await self.session.execute(
                select(AgentRun)
                .where(AgentRun.id == run_id, AgentRun.status.in_(ACTIVE_STATUSES))
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalar_one_or_none()


def artifact_part(artifact: Artifact) -> dict[str, Any]:
    """The `data-artifact` payload shared by the stream and the stored message."""
    return {"id": str(artifact.id), "title": artifact.title, "mime_type": artifact.mime_type}
