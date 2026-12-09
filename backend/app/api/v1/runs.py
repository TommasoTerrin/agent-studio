import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter
from pydantic import BaseModel
from sqlalchemy import select

from app.api.deps import CurrentUser, SessionDep
from app.core.errors import NotFoundError
from app.models.chat import AgentRun, Artifact

router = APIRouter(prefix="/runs", tags=["runs"])


class RunOut(BaseModel):
    id: uuid.UUID
    status: str
    agent_id: str
    conversation_id: uuid.UUID
    model: str | None
    usage: dict[str, Any] | None
    created_at: datetime
    ended_at: datetime | None
    error_code: str | None
    artifact_id: uuid.UUID | None


@router.get("/{run_id}")
async def get_run(run_id: uuid.UUID, user: CurrentUser, session: SessionDep) -> RunOut:
    """Run status for its owner. Brief, output and error details are deliberately not exposed."""
    run = (
        await session.execute(
            select(AgentRun).where(AgentRun.id == run_id, AgentRun.user_id == user.id)
        )
    ).scalar_one_or_none()
    if run is None:
        raise NotFoundError(title="Run not found")
    artifact_id = (
        await session.execute(select(Artifact.id).where(Artifact.run_id == run.id))
    ).scalar_one_or_none()
    return RunOut(
        id=run.id,
        status=run.status,
        agent_id=run.agent_id,
        conversation_id=run.conversation_id,
        model=run.model,
        usage=run.usage,
        created_at=run.created_at,
        ended_at=run.ended_at,
        error_code=run.error_code,
        artifact_id=artifact_id,
    )
