"""The anonymous tracker API: one plan per token, no sign-in, same-origin writes only."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Path, Query

from app.api.deps import SessionDep
from app.modules.workouts.schemas import PublicStateOut, SetIn
from app.modules.workouts.tracker import TrackerService

router = APIRouter(prefix="/public/workouts", tags=["workouts"])

# No max length here: an over-long token must get the same 404 as any unknown one, not a 422.
Token = Annotated[str, Path(min_length=1)]


@router.get("/{token}")
async def read_tracker(token: Token, session: SessionDep) -> PublicStateOut:
    """The tracker state: the plan, the session in progress and each exercise's last set."""
    service = TrackerService(session)
    plan = await service.plan_for_token(token)
    state = await service.state(plan)
    await session.commit()  # reading closes a session left in progress for more than 24 h
    return state


@router.post("/{token}/session")
async def start_or_resume(token: Token, session: SessionDep) -> PublicStateOut:
    """Start a session, or resume the one already in progress."""
    service = TrackerService(session)
    plan = await service.plan_for_token(token)
    await service.start_session(plan)
    state = await service.state(plan)
    await session.commit()
    return state


@router.post("/{token}/session/sets")
async def log_set(token: Token, body: SetIn, session: SessionDep) -> PublicStateOut:
    """Log the next set of one exercise, in order."""
    service = TrackerService(session)
    plan = await service.plan_for_token(token)
    await service.log_set(plan, body)
    state = await service.state(plan)
    await session.commit()
    return state


@router.delete("/{token}/session/sets/last")
async def undo_last_set(
    token: Token,
    session: SessionDep,
    exercise_id: Annotated[uuid.UUID, Query()],
) -> PublicStateOut:
    """Remove the most recently logged set of one exercise."""
    service = TrackerService(session)
    plan = await service.plan_for_token(token)
    await service.undo_last_set(plan, exercise_id)
    state = await service.state(plan)
    await session.commit()
    return state


@router.post("/{token}/session/finish")
async def finish_session(token: Token, session: SessionDep) -> PublicStateOut:
    """Complete the session in progress, or discard it when nothing was logged."""
    service = TrackerService(session)
    plan = await service.plan_for_token(token)
    await service.finish_session(plan)
    state = await service.state(plan)
    await session.commit()
    return state
