"""The owner's workout insights, computed in SQL on request.

Everything counts only the owner's plans and completed sessions: sets logged in a session still
in progress appear once the session is finished. Exercises are grouped across plans by `name_key`
and shown with the spelling of the most recent plan that used them.
"""

import uuid
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import ColumnElement, Date, and_, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.workout import WorkoutExercise, WorkoutPlan, WorkoutSession, WorkoutSet
from app.modules.workouts.schemas import (
    BestLoadOut,
    ExerciseSeriesOut,
    InsightsOut,
    LongestTimeOut,
    OneRepMaxOut,
    RecordOut,
    SeriesPointOut,
    SessionAdherenceOut,
    WeekOut,
)

WEEKS = 12
EPLEY_MAX_REPS = 12
EPLEY_DIVISOR = 30.0


def utcnow() -> datetime:
    return datetime.now(UTC)


def _session_at() -> ColumnElement[datetime]:
    """When a session happened: its end when finished, else its start."""
    return func.coalesce(WorkoutSession.ended_at, WorkoutSession.started_at)


def _week_start(day: date) -> date:
    """The Monday of the ISO week the day falls in."""
    return day - timedelta(days=day.weekday())


def _kg(value: Any) -> float:
    return float(value)


class InsightsService:
    def __init__(self, session: AsyncSession, now: Callable[[], datetime] | None = None) -> None:
        self.session = session
        self._now = now or utcnow

    def now(self) -> datetime:
        return self._now()

    async def for_user(self, user_id: uuid.UUID) -> InsightsOut:
        names = await self._latest_names(user_id)
        return InsightsOut(
            series=await self._series(user_id, names),
            records=await self._records(user_id, names),
            weeks=await self._weeks(user_id),
            sessions=await self._adherence(user_id),
        )

    async def _latest_names(self, user_id: uuid.UUID) -> dict[str, tuple[str, str]]:
        """Per `name_key`, the name and kind of the most recent exercise row (latest spelling)."""
        ranked = (
            select(
                WorkoutExercise.name_key.label("name_key"),
                WorkoutExercise.name.label("name"),
                WorkoutExercise.kind.label("kind"),
                func.row_number()
                .over(
                    partition_by=WorkoutExercise.name_key,
                    order_by=(
                        WorkoutPlan.created_at.desc(),
                        WorkoutPlan.id.desc(),
                        WorkoutExercise.position.asc(),
                    ),
                )
                .label("rank"),
            )
            .select_from(WorkoutExercise)
            .join(WorkoutPlan, WorkoutPlan.id == WorkoutExercise.plan_id)
            .where(WorkoutPlan.user_id == user_id)
            .subquery()
        )
        rows = (
            await self.session.execute(
                select(ranked.c.name_key, ranked.c.name, ranked.c.kind).where(ranked.c.rank == 1)
            )
        ).all()
        return {row.name_key: (row.name, row.kind) for row in rows}

    def _logged(self, user_id: uuid.UUID):
        """Sets of the owner's completed sessions with their session, plan and exercise."""
        return (
            select(
                WorkoutSession.id.label("session_id"),
                _session_at().label("at"),
                WorkoutPlan.id.label("plan_id"),
                WorkoutPlan.title.label("plan_title"),
                WorkoutExercise.name_key.label("name_key"),
                WorkoutSet.id.label("set_id"),
                WorkoutSet.reps.label("reps"),
                WorkoutSet.seconds.label("seconds"),
                WorkoutSet.load_kg.label("load_kg"),
            )
            .select_from(WorkoutSet)
            .join(WorkoutSession, WorkoutSession.id == WorkoutSet.session_id)
            .join(WorkoutPlan, WorkoutPlan.id == WorkoutSession.plan_id)
            .join(WorkoutExercise, WorkoutExercise.id == WorkoutSet.exercise_id)
            .where(WorkoutPlan.user_id == user_id, WorkoutSession.status == "completed")
            .subquery()
        )

    async def _series(
        self, user_id: uuid.UUID, names: dict[str, tuple[str, str]]
    ) -> list[ExerciseSeriesOut]:
        """Per exercise with loaded sets: the heaviest added load of each session, in order."""
        logged = self._logged(user_id)
        rows = (
            await self.session.execute(
                select(
                    logged.c.name_key,
                    logged.c.at,
                    func.max(logged.c.load_kg).label("load_kg"),
                )
                .where(logged.c.load_kg.is_not(None))
                .group_by(logged.c.name_key, logged.c.session_id, logged.c.at)
                .order_by(logged.c.name_key, logged.c.at, logged.c.session_id)
            )
        ).all()
        points: dict[str, list[SeriesPointOut]] = {}
        for row in rows:
            points.setdefault(row.name_key, []).append(
                SeriesPointOut(at=row.at, load_kg=_kg(row.load_kg))
            )
        return [
            ExerciseSeriesOut(name_key=key, name=self._name(names, key), points=group)
            for key, group in sorted(points.items())
        ]

    async def _records(
        self, user_id: uuid.UUID, names: dict[str, tuple[str, str]]
    ) -> list[RecordOut]:
        """Best load, best Epley estimate (sets up to 12 reps) and longest time per exercise."""
        logged = self._logged(user_id)
        best_load: dict[str, BestLoadOut] = {}
        rows = (
            await self.session.execute(
                select(
                    logged.c.name_key,
                    logged.c.load_kg,
                    logged.c.reps,
                    logged.c.seconds,
                    logged.c.at,
                )
                .where(logged.c.load_kg.is_not(None))
                .order_by(
                    logged.c.name_key,
                    logged.c.load_kg.desc(),
                    logged.c.at.desc(),
                    logged.c.set_id.desc(),
                )
            )
        ).all()
        for row in rows:
            best_load.setdefault(
                row.name_key,
                BestLoadOut(
                    load_kg=_kg(row.load_kg), reps=row.reps, seconds=row.seconds, at=row.at
                ),
            )

        estimated: dict[str, OneRepMaxOut] = {}
        epley = logged.c.load_kg * (1 + logged.c.reps / EPLEY_DIVISOR)
        rows = (
            await self.session.execute(
                select(
                    logged.c.name_key,
                    logged.c.load_kg,
                    logged.c.reps,
                    logged.c.at,
                    epley.label("value_kg"),
                )
                .where(
                    logged.c.load_kg.is_not(None),
                    logged.c.reps.is_not(None),
                    logged.c.reps <= EPLEY_MAX_REPS,
                )
                .order_by(
                    logged.c.name_key,
                    epley.desc(),
                    logged.c.at.desc(),
                    logged.c.set_id.desc(),
                )
            )
        ).all()
        for row in rows:
            estimated.setdefault(
                row.name_key,
                OneRepMaxOut(
                    load_kg=_kg(row.load_kg),
                    reps=int(row.reps),
                    value_kg=round(_kg(row.value_kg), 1),
                    at=row.at,
                ),
            )

        longest: dict[str, LongestTimeOut] = {}
        rows = (
            await self.session.execute(
                select(logged.c.name_key, logged.c.seconds, logged.c.at)
                .where(logged.c.seconds.is_not(None))
                .order_by(
                    logged.c.name_key,
                    logged.c.seconds.desc(),
                    logged.c.at.desc(),
                    logged.c.set_id.desc(),
                )
            )
        ).all()
        for row in rows:
            longest.setdefault(row.name_key, LongestTimeOut(seconds=int(row.seconds), at=row.at))

        keys = sorted(set(best_load) | set(estimated) | set(longest))
        return [
            RecordOut(
                name_key=key,
                name=self._name(names, key),
                kind=self._kind(names, key),
                best_load=best_load.get(key),
                estimated_1rm=estimated.get(key),
                longest_time=longest.get(key),
            )
            for key in keys
        ]

    async def _weeks(self, user_id: uuid.UUID) -> list[WeekOut]:
        """Completed sessions per ISO week for the last 12 weeks, zero weeks included."""
        current = _week_start(self.now().astimezone(UTC).date())
        starts = [current - timedelta(weeks=offset) for offset in range(WEEKS - 1, -1, -1)]
        first = datetime.combine(starts[0], time.min, tzinfo=UTC)
        end = datetime.combine(current + timedelta(weeks=1), time.min, tzinfo=UTC)
        at = _session_at()
        # `timezone('UTC', timestamptz)` makes the week boundary independent of the server's TZ.
        week = func.date_trunc("week", func.timezone("UTC", at))
        rows = (
            await self.session.execute(
                select(
                    cast(week, Date).label("week_start"),
                    func.count().label("sessions"),
                )
                .select_from(WorkoutSession)
                .join(WorkoutPlan, WorkoutPlan.id == WorkoutSession.plan_id)
                .where(
                    WorkoutPlan.user_id == user_id,
                    WorkoutSession.status == "completed",
                    at >= first,
                    at < end,
                )
                .group_by(week)
            )
        ).all()
        counts = {row.week_start: int(row.sessions) for row in rows}
        return [WeekOut(week_start=start, sessions=counts.get(start, 0)) for start in starts]

    async def _adherence(self, user_id: uuid.UUID) -> list[SessionAdherenceOut]:
        """Planned versus done for each completed session, most recent first."""
        at = _session_at()
        planned = (
            select(func.coalesce(func.sum(WorkoutExercise.sets), 0))
            .select_from(WorkoutExercise)
            .where(WorkoutExercise.plan_id == WorkoutPlan.id)
            .correlate(WorkoutPlan)
            .scalar_subquery()
        )
        below = func.count().filter(
            or_(
                and_(
                    WorkoutExercise.kind == "reps",
                    WorkoutSet.reps < WorkoutExercise.reps_min,
                ),
                and_(
                    WorkoutExercise.kind == "time",
                    WorkoutSet.seconds < WorkoutExercise.seconds,
                ),
            )
        )
        rows = (
            await self.session.execute(
                select(
                    WorkoutSession.id.label("session_id"),
                    WorkoutPlan.title.label("plan_title"),
                    at.label("at"),
                    planned.label("planned_sets"),
                    func.count(WorkoutSet.id).label("logged_sets"),
                    below.label("below_target"),
                )
                .select_from(WorkoutSession)
                .join(WorkoutPlan, WorkoutPlan.id == WorkoutSession.plan_id)
                .outerjoin(WorkoutSet, WorkoutSet.session_id == WorkoutSession.id)
                .outerjoin(WorkoutExercise, WorkoutExercise.id == WorkoutSet.exercise_id)
                .where(WorkoutPlan.user_id == user_id, WorkoutSession.status == "completed")
                .group_by(WorkoutSession.id, WorkoutPlan.id, at)
                .order_by(at.desc(), WorkoutSession.id.desc())
            )
        ).all()
        return [
            SessionAdherenceOut(
                session_id=row.session_id,
                plan_title=row.plan_title,
                at=row.at,
                planned_sets=int(row.planned_sets),
                logged_sets=int(row.logged_sets),
                below_target=int(row.below_target),
            )
            for row in rows
        ]

    @staticmethod
    def _name(names: dict[str, tuple[str, str]], key: str) -> str:
        return names[key][0] if key in names else key

    @staticmethod
    def _kind(names: dict[str, tuple[str, str]], key: str) -> str:
        return names[key][1] if key in names else "reps"
