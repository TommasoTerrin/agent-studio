"""The anonymous tracker: session lifecycle scoped to one plan's token (the caller commits)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlalchemy import exists, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import NotFoundError
from app.models.workout import WorkoutPlan, WorkoutSession, WorkoutSet

STALE_AFTER = timedelta(hours=24)


def utcnow() -> datetime:
    return datetime.now(UTC)


class TrackerService:
    """State and writes of one plan reached through its tracker token.

    The token is the only credential: nothing here reads a user or a session cookie.
    """

    def __init__(self, session: AsyncSession, now: Callable[[], datetime] | None = None) -> None:
        self.session = session
        self._now = now or utcnow

    def now(self) -> datetime:
        return self._now()

    async def plan_for_token(self, token: str) -> WorkoutPlan:
        """The plan behind the token, with its exercises; unknown and revoked tokens are the
        same 404."""
        statement = (
            select(WorkoutPlan)
            .where(WorkoutPlan.token == token)
            .options(selectinload(WorkoutPlan.exercises))
        )
        plan = (await self.session.execute(statement)).scalar_one_or_none()
        if plan is None:
            raise NotFoundError(title="Tracker link not found")
        return plan

    async def in_progress(self, plan_id: uuid.UUID) -> WorkoutSession | None:
        statement = select(WorkoutSession).where(
            WorkoutSession.plan_id == plan_id, WorkoutSession.status == "in_progress"
        )
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def close_stale(self, plan: WorkoutPlan) -> None:
        """Close a session in progress older than 24 h: completed if it has sets, else discarded."""
        session = await self.in_progress(plan.id)
        if session is None or self.now() - session.started_at <= STALE_AFTER:
            return
        await self._close(session)

    async def start_session(self, plan: WorkoutPlan) -> WorkoutSession:
        """Start a session or return the one in progress; concurrent starts give one session."""
        await self.close_stale(plan)
        existing = await self.in_progress(plan.id)
        if existing is not None:
            return existing
        statement = (
            pg_insert(WorkoutSession)
            .values(
                id=uuid.uuid4(),
                plan_id=plan.id,
                status="in_progress",
                started_at=self.now(),
            )
            .on_conflict_do_nothing(
                index_elements=["plan_id"],
                index_where=text("status = 'in_progress'"),
            )
        )
        await self.session.execute(statement)
        session = await self.in_progress(plan.id)
        if session is None:
            raise RuntimeError("the in-progress session vanished")
        return session

    async def finish_session(self, plan: WorkoutPlan) -> None:
        """Complete the session in progress, or discard it when nothing was logged."""
        session = await self.in_progress(plan.id)
        if session is None:
            return
        await self._close(session)

    async def _close(self, session: WorkoutSession) -> None:
        if await self._has_sets(session.id):
            session.status = "completed"
            session.ended_at = self.now()
            await self.session.flush()
            return
        await self.session.delete(session)
        await self.session.flush()

    async def _has_sets(self, session_id: uuid.UUID) -> bool:
        statement = select(exists().where(WorkoutSet.session_id == session_id))
        return bool((await self.session.execute(statement)).scalar_one())
