"""The anonymous workout tracker (spec workout-tracking): session lifecycle at service level."""

import asyncio
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from app.models.chat import Conversation
from app.models.workout import WorkoutExercise, WorkoutPlan, WorkoutSession, WorkoutSet
from app.modules.workouts.schemas import SavedPlanIn
from app.modules.workouts.service import WorkoutService
from app.modules.workouts.tracker import TrackerService
from tests.integration.helpers import make_user
from tests.integration.runs_helpers import insert_succeeded_run

pytestmark = pytest.mark.integration

T0 = datetime(2026, 1, 5, 9, 0, tzinfo=UTC)

EXERCISES: list[dict[str, Any]] = [
    {
        "name": "Bench press",
        "kind": "reps",
        "sets": 2,
        "reps_min": 8,
        "reps_max": 8,
        "load_kg": 60,
    },
    {"name": "Plank", "kind": "time", "sets": 2, "seconds": 45},
]


class Clock:
    def __init__(self, value: datetime) -> None:
        self.value = value

    def __call__(self) -> datetime:
        return self.value


@dataclass(frozen=True)
class Seeded:
    plan_id: uuid.UUID
    token: str
    user_id: uuid.UUID
    exercise_ids: list[uuid.UUID]


async def seed_plan(app: FastAPI, exercises: list[dict[str, Any]] | None = None) -> Seeded:
    """A saved plan with its exercises, created through the real save path."""
    chosen = EXERCISES if exercises is None else exercises
    uid = await make_user(app, email=f"{uuid.uuid4()}@example.com")
    async with app.state.sessionmaker() as session:
        conversation = Conversation(user_id=uid, agent_id="workout", title="t")
        session.add(conversation)
        await session.flush()
        run = await insert_succeeded_run(
            session,
            uid,
            conversation.id,
            {"kind": "draft", "description": "bench 2x8 at 60 kg, plank 2x45s"},
            {"title": "Push day", "exercises": chosen, "remarks": []},
            agent_id="workout",
        )
        plan, _ = await WorkoutService(session).save(
            uid,
            run.id,
            SavedPlanIn.model_validate({"title": "Push day", "exercises": chosen}),
        )
        await session.commit()
        return Seeded(
            plan_id=plan.id,
            token=plan.token,
            user_id=uid,
            exercise_ids=[exercise.id for exercise in plan.exercises],
        )


async def seeded_plan(app: FastAPI, seeded: Seeded) -> WorkoutPlan:
    async with app.state.sessionmaker() as session:
        return await TrackerService(session).plan_for_token(seeded.token)


async def sessions_of(app: FastAPI, plan_id: uuid.UUID) -> list[WorkoutSession]:
    async with app.state.sessionmaker() as session:
        rows = await session.execute(
            select(WorkoutSession)
            .where(WorkoutSession.plan_id == plan_id)
            .order_by(WorkoutSession.started_at)
        )
        return list(rows.scalars())


async def log_set(
    app: FastAPI, session_id: uuid.UUID, exercise_id: uuid.UUID, set_no: int = 1
) -> uuid.UUID:
    async with app.state.sessionmaker() as session:
        row = WorkoutSet(
            session_id=session_id,
            exercise_id=exercise_id,
            set_no=set_no,
            reps=8,
            load_kg=Decimal("60"),
            logged_at=T0,
        )
        session.add(row)
        await session.commit()
        return row.id


async def test_start_creates_a_session_and_returns_it_again(
    app: FastAPI,
) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        first = await service.start_session(plan)
        second = await service.start_session(plan)
        await session.commit()
        assert first.id == second.id
        assert first.status == "in_progress"
        assert first.started_at == T0
    assert len(await sessions_of(app, seeded.plan_id)) == 1


async def test_concurrent_starts_give_one_session(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)

    async def start_once() -> uuid.UUID:
        async with app.state.sessionmaker() as session:
            service = TrackerService(session, clock)
            plan = await service.plan_for_token(seeded.token)
            session_row = await service.start_session(plan)
            await session.commit()
            return session_row.id

    first, second = await asyncio.gather(start_once(), start_once())

    assert first == second
    sessions = await sessions_of(app, seeded.plan_id)
    assert len(sessions) == 1
    assert sessions[0].status == "in_progress"


async def test_finish_with_sets_completes_the_session(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        started = await service.start_session(plan)
        await session.commit()
    await log_set(app, started.id, seeded.exercise_ids[0])
    clock.value = T0 + timedelta(hours=1)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.finish_session(plan)
        await session.commit()

    (session_row,) = await sessions_of(app, seeded.plan_id)
    assert session_row.status == "completed"
    assert session_row.ended_at == T0 + timedelta(hours=1)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        assert await service.in_progress(plan.id) is None
        fresh = await service.start_session(plan)
        await session.commit()
        assert fresh.id != started.id
        assert fresh.started_at == clock.value


async def test_finishing_an_empty_session_discards_it(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.start_session(plan)
        await service.finish_session(plan)
        await session.commit()

    assert await sessions_of(app, seeded.plan_id) == []


async def test_finish_without_a_session_is_a_noop(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, Clock(T0))
        plan = await service.plan_for_token(seeded.token)
        await service.finish_session(plan)
        await session.commit()
    assert await sessions_of(app, seeded.plan_id) == []


async def test_stale_session_with_sets_is_closed_when_opened(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        started = await service.start_session(plan)
        await session.commit()
    await log_set(app, started.id, seeded.exercise_ids[0])
    clock.value = T0 + timedelta(hours=30)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.close_stale(plan)
        await session.commit()
        assert await service.in_progress(seeded.plan_id) is None

    (session_row,) = await sessions_of(app, seeded.plan_id)
    assert session_row.status == "completed"
    assert session_row.ended_at == T0 + timedelta(hours=30)


async def test_stale_empty_session_is_discarded(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.start_session(plan)
        await session.commit()
    clock.value = T0 + timedelta(hours=30)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.close_stale(plan)
        await session.commit()

    assert await sessions_of(app, seeded.plan_id) == []


async def test_recent_session_stays_in_progress(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.start_session(plan)
        await session.commit()
    clock.value = T0 + timedelta(hours=23)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.close_stale(plan)
        await session.commit()
        still = await service.in_progress(seeded.plan_id)
        assert still is not None

    (session_row,) = await sessions_of(app, seeded.plan_id)
    assert session_row.status == "in_progress"
    assert session_row.ended_at is None


async def test_plan_for_unknown_token_is_404(app: FastAPI) -> None:
    from app.core.errors import NotFoundError

    async with app.state.sessionmaker() as session:
        with pytest.raises(NotFoundError) as exc:
            await TrackerService(session).plan_for_token("no-such-token")
    assert exc.value.status == 404


async def test_plan_for_token_returns_the_plan_with_its_exercises(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    plan = await seeded_plan(app, seeded)
    assert plan.id == seeded.plan_id
    assert [exercise.name for exercise in plan.exercises] == ["Bench press", "Plank"]
    assert plan.title == "Push day"


async def test_exercise_rows_store_the_plan_values(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    async with app.state.sessionmaker() as session:
        rows = await session.execute(
            select(WorkoutExercise)
            .where(WorkoutExercise.plan_id == seeded.plan_id)
            .order_by(WorkoutExercise.position)
        )
        bench, plank = list(rows.scalars())
    assert bench.kind == "reps"
    assert (bench.sets, bench.reps_min, bench.load_kg) == (2, 8, Decimal("60"))
    assert (plank.kind, plank.sets, plank.seconds) == ("time", 2, 45)


async def test_sessions_are_counted_for_the_plan(app: FastAPI) -> None:
    seeded = await seed_plan(app)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, Clock(T0))
        plan = await service.plan_for_token(seeded.token)
        await service.start_session(plan)
        await session.commit()
    async with app.state.sessionmaker() as session:
        count = (
            await session.execute(
                select(func.count())
                .select_from(WorkoutSession)
                .where(WorkoutSession.plan_id == seeded.plan_id)
            )
        ).scalar_one()
    assert count == 1
