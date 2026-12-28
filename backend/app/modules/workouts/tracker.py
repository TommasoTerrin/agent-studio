"""The anonymous tracker: session lifecycle scoped to one plan's token (the caller commits)."""

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi.exceptions import RequestValidationError
from sqlalchemy import exists, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.errors import AppError, NotFoundError
from app.models.workout import WorkoutExercise, WorkoutPlan, WorkoutSession, WorkoutSet
from app.modules.workouts.schemas import (
    PublicExerciseOut,
    PublicSessionOut,
    PublicSetOut,
    PublicStateOut,
    SetIn,
    field_error,
    load_decimal,
)

STALE_AFTER = timedelta(hours=24)
# Tokens are 43 characters; anything longer cannot exist and gets the same 404 without a query.
TOKEN_MAX = 64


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
        if len(token) > TOKEN_MAX:
            raise NotFoundError(title="Tracker link not found")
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
        """Close a session in progress older than 24 h: completed if it has sets, else discarded.

        A forgotten session ends when its last set was logged, not when it is found, so insights
        date it on the day of the training.
        """
        session = await self.in_progress(plan.id)
        if session is None or self.now() - session.started_at <= STALE_AFTER:
            return
        await self._close(session, ended_at=await self._last_logged_at(session.id))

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

    async def logged_sets(self, session_id: uuid.UUID, exercise_id: uuid.UUID) -> list[WorkoutSet]:
        statement = (
            select(WorkoutSet)
            .where(
                WorkoutSet.session_id == session_id,
                WorkoutSet.exercise_id == exercise_id,
            )
            .order_by(WorkoutSet.set_no)
        )
        return list((await self.session.execute(statement)).scalars())

    async def log_set(self, plan: WorkoutPlan, entry: SetIn) -> WorkoutSet:
        """Log the next set of one exercise, in order; values come validated by `SetIn`."""
        exercise = self._exercise(plan, entry.exercise_id)
        await self.close_stale(plan)  # a tab left open for a day must not extend the old session
        session = await self._require_session(plan.id)
        errors = _value_errors(exercise, entry)
        logged = await self.logged_sets(session.id, exercise.id)
        expected = (logged[-1].set_no + 1) if logged else 1
        if entry.set_no != expected:
            errors.append(
                field_error(
                    ("body", "set_no"),
                    f"the next set to log is set {expected}",
                    "out_of_order",
                )
            )
        if errors:
            raise RequestValidationError(errors)
        row = WorkoutSet(
            session_id=session.id,
            exercise_id=exercise.id,
            set_no=entry.set_no,
            reps=entry.reps,
            seconds=entry.seconds,
            load_kg=load_decimal(entry.load_kg),
            logged_at=self.now(),
        )
        self.session.add(row)
        try:
            async with self.session.begin_nested():
                await self.session.flush()
        except IntegrityError as exc:
            raise RequestValidationError(
                [field_error(("body", "set_no"), "this set is already logged", "already_logged")]
            ) from exc
        return row

    async def undo_last_set(self, plan: WorkoutPlan, exercise_id: uuid.UUID) -> None:
        """Remove the most recently logged set of an exercise; earlier sets stay."""
        exercise = self._exercise(plan, exercise_id)
        await self.close_stale(plan)
        session = await self._require_session(plan.id)
        logged = await self.logged_sets(session.id, exercise.id)
        if not logged:
            raise NotFoundError(title="No set to undo")
        await self.session.delete(logged[-1])
        await self.session.flush()

    def _exercise(self, plan: WorkoutPlan, exercise_id: uuid.UUID) -> WorkoutExercise:
        for exercise in plan.exercises:
            if exercise.id == exercise_id:
                return exercise
        raise NotFoundError(title="Exercise not found")

    async def state(self, plan: WorkoutPlan) -> PublicStateOut:
        """The plan, the session in progress and each exercise's last set: all the tracker sees."""
        await self.close_stale(plan)
        current = await self.in_progress(plan.id)
        logged = await self._sets_by_exercise(current.id) if current is not None else {}
        last_time = await self._last_time(plan.id)
        exercises = [
            _exercise_out(
                exercise,
                logged.get(exercise.id, []),
                last_time.get(exercise.id),
            )
            for exercise in plan.exercises
        ]
        return PublicStateOut(
            title=plan.title,
            exercises=exercises,
            session=(
                PublicSessionOut(started_at=current.started_at) if current is not None else None
            ),
        )

    async def _sets_by_exercise(self, session_id: uuid.UUID) -> dict[uuid.UUID, list[WorkoutSet]]:
        statement = (
            select(WorkoutSet)
            .where(WorkoutSet.session_id == session_id)
            .order_by(WorkoutSet.exercise_id, WorkoutSet.set_no)
        )
        grouped: dict[uuid.UUID, list[WorkoutSet]] = {}
        for row in (await self.session.execute(statement)).scalars():
            grouped.setdefault(row.exercise_id, []).append(row)
        return grouped

    async def _last_time(self, plan_id: uuid.UUID) -> dict[uuid.UUID, WorkoutSet]:
        """Per exercise, the last logged set of the plan's most recent completed session."""
        latest = (
            await self.session.execute(
                select(WorkoutSession.id)
                .where(
                    WorkoutSession.plan_id == plan_id,
                    WorkoutSession.status == "completed",
                )
                .order_by(
                    WorkoutSession.ended_at.desc().nulls_last(),
                    WorkoutSession.started_at.desc(),
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if latest is None:
            return {}
        statement = (
            select(WorkoutSet)
            .where(WorkoutSet.session_id == latest)
            .order_by(WorkoutSet.exercise_id, WorkoutSet.set_no.desc())
        )
        last: dict[uuid.UUID, WorkoutSet] = {}
        for row in (await self.session.execute(statement)).scalars():
            last.setdefault(row.exercise_id, row)
        return last

    async def _require_session(self, plan_id: uuid.UUID) -> WorkoutSession:
        session = await self.in_progress(plan_id)
        if session is None:
            raise AppError("no_session", 409, "No workout in progress", "Start a workout first.")
        return session

    async def _close(self, session: WorkoutSession, ended_at: datetime | None = None) -> None:
        if await self._has_sets(session.id):
            session.status = "completed"
            session.ended_at = ended_at or self.now()
            await self.session.flush()
            return
        await self.session.delete(session)
        await self.session.flush()

    async def _last_logged_at(self, session_id: uuid.UUID) -> datetime | None:
        statement = select(func.max(WorkoutSet.logged_at)).where(
            WorkoutSet.session_id == session_id
        )
        return (await self.session.execute(statement)).scalar_one_or_none()

    async def _has_sets(self, session_id: uuid.UUID) -> bool:
        statement = select(exists().where(WorkoutSet.session_id == session_id))
        return bool((await self.session.execute(statement)).scalar_one())


def _set_out(row: WorkoutSet) -> PublicSetOut:
    return PublicSetOut(
        set_no=row.set_no,
        reps=row.reps,
        seconds=row.seconds,
        load_kg=None if row.load_kg is None else float(row.load_kg),
    )


def _exercise_out(
    exercise: WorkoutExercise,
    logged: list[WorkoutSet],
    last_time: WorkoutSet | None,
) -> PublicExerciseOut:
    last = logged[-1] if logged else None
    next_no = (last.set_no + 1) if last is not None else 1
    # Planned sets are prefilled from the plan; only extra sets repeat the last logged set.
    source = last if last is not None and next_no > (exercise.sets or 0) else None
    if exercise.kind == "reps":
        next_reps = source.reps if source is not None else exercise.reps_min
        next_seconds = None
    else:
        next_reps = None
        next_seconds = source.seconds if source is not None else exercise.seconds
    next_load = source.load_kg if source is not None else exercise.load_kg
    return PublicExerciseOut(
        id=exercise.id,
        name=exercise.name,
        notes=exercise.notes,
        kind=exercise.kind,
        sets=exercise.sets,
        reps_min=exercise.reps_min,
        reps_max=exercise.reps_max,
        seconds=exercise.seconds,
        load_kg=None if exercise.load_kg is None else float(exercise.load_kg),
        rest_s=exercise.rest_s,
        logged=[_set_out(row) for row in logged],
        next=PublicSetOut(
            set_no=next_no,
            reps=next_reps,
            seconds=next_seconds,
            load_kg=None if next_load is None else float(next_load),
        ),
        last_time=None if last_time is None else _set_out(last_time),
    )


def _value_errors(exercise: WorkoutExercise, entry: SetIn) -> list[dict[str, object]]:
    """A reps exercise logs reps only, a time exercise seconds only."""
    errors: list[dict[str, object]] = []
    if exercise.kind == "reps":
        if entry.reps is None:
            errors.append(
                field_error(("body", "reps"), "reps is required for a reps exercise", "missing")
            )
        if entry.seconds is not None:
            errors.append(
                field_error(("body", "seconds"), "a reps exercise has no seconds", "unexpected")
            )
    else:
        if entry.seconds is None:
            errors.append(
                field_error(
                    ("body", "seconds"),
                    "seconds is required for a time exercise",
                    "missing",
                )
            )
        if entry.reps is not None:
            errors.append(
                field_error(("body", "reps"), "a time exercise has no reps", "unexpected")
            )
    return errors
