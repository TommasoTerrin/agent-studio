"""The anonymous workout tracker (spec workout-tracking): session lifecycle at service level."""

import asyncio
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from app.core.errors import AppError, NotFoundError
from app.models.workout import WorkoutExercise, WorkoutSession
from app.modules.workouts.schemas import SetIn
from app.modules.workouts.tracker import TrackerService
from tests.integration.workout_helpers import (
    T0,
    Clock,
    Seeded,
    log_set_row,
    seed_plan,
    seeded_plan,
    sessions_of,
    sets_of,
)

pytestmark = pytest.mark.integration


@pytest.fixture
async def seeded(app: FastAPI) -> Seeded:
    return await seed_plan(app)


async def test_start_creates_a_session_and_returns_it_again(app: FastAPI) -> None:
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
    await log_set_row(app, started.id, seeded.exercise_ids[0])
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
    await log_set_row(app, started.id, seeded.exercise_ids[0])
    clock.value = T0 + timedelta(hours=30)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.close_stale(plan)
        await session.commit()
        assert await service.in_progress(seeded.plan_id) is None

    (session_row,) = await sessions_of(app, seeded.plan_id)
    assert session_row.status == "completed"
    # Dated on the day of the training (its last set), not on the day it was found.
    assert session_row.ended_at == T0


async def test_logging_into_a_stale_session_does_not_extend_it(app: FastAPI) -> None:
    """A tab left open for a day: the old session is closed, the new set is refused."""
    seeded = await seed_plan(app)
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        started = await service.start_session(plan)
        await session.commit()
    await log_set_row(app, started.id, seeded.exercise_ids[0])
    clock.value = T0 + timedelta(hours=30)

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        with pytest.raises(AppError) as exc:
            await service.log_set(
                plan,
                SetIn(exercise_id=seeded.exercise_ids[0], set_no=2, reps=8, load_kg=60),
            )
    assert exc.value.code == "no_session"
    (session_row,) = await sessions_of(app, seeded.plan_id)
    assert len(await sets_of(app, session_row.id)) == 1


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
    async with app.state.sessionmaker() as session:
        with pytest.raises(NotFoundError) as exc:
            await TrackerService(session).plan_for_token("no-such-token")
    assert exc.value.status == 404


async def test_plan_for_token_returns_the_plan_with_its_exercises(
    app: FastAPI, seeded: Seeded
) -> None:
    plan = await seeded_plan(app, seeded)
    assert plan.id == seeded.plan_id
    assert [exercise.name for exercise in plan.exercises] == ["Bench press", "Plank"]
    assert plan.title == "Push day"


async def test_exercise_rows_store_the_plan_values(app: FastAPI, seeded: Seeded) -> None:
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


async def test_sessions_are_counted_for_the_plan(app: FastAPI, seeded: Seeded) -> None:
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
