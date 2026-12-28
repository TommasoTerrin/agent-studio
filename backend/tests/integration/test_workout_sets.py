"""Logging sets through the tracker (spec workout-tracking): order, values, extra sets, undo."""

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from app.core.errors import AppError, NotFoundError
from app.models.workout import WorkoutPlan
from app.modules.workouts.schemas import SetIn
from app.modules.workouts.tracker import TrackerService
from tests.integration.workout_helpers import (
    T0,
    Clock,
    Seeded,
    seed_plan,
    sessions_of,
    sets_of,
)

pytestmark = pytest.mark.integration


@pytest.fixture
async def seeded(app: FastAPI) -> Seeded:
    return await seed_plan(app)


def set_in(
    exercise_id: Any,
    set_no: int,
    *,
    reps: int | None = None,
    seconds: int | None = None,
    load_kg: float | None = None,
) -> SetIn:
    return SetIn(
        exercise_id=exercise_id,
        set_no=set_no,
        reps=reps,
        seconds=seconds,
        load_kg=load_kg,
    )


def locs_of(exc: pytest.ExceptionInfo[RequestValidationError]) -> list[list[Any]]:
    errors: list[dict[str, Any]] = exc.value.errors()  # pyright: ignore[reportAssignmentType]
    return [list(error["loc"]) for error in errors]


async def started(app: FastAPI, seeded: Seeded) -> tuple[Clock, WorkoutPlan]:
    """A plan with a session in progress and the clock of the test."""
    clock = Clock(T0)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        plan = await service.plan_for_token(seeded.token)
        await service.start_session(plan)
        await session.commit()
    return clock, plan


async def logged_rows(app: FastAPI, seeded: Seeded) -> list[Any]:
    (session_row,) = await sessions_of(app, seeded.plan_id)
    return list(await sets_of(app, session_row.id))


async def test_log_set_stores_the_given_values(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=8, load_kg=60))
        await session.commit()

    (row,) = await logged_rows(app, seeded)
    assert (row.exercise_id, row.set_no, row.reps, row.seconds) == (
        seeded.exercise_ids[0],
        1,
        8,
        None,
    )
    assert row.load_kg is not None and float(row.load_kg) == 60
    assert row.logged_at == T0


async def test_fewer_reps_than_planned_are_kept(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=6))
        await session.commit()
    (row,) = await logged_rows(app, seeded)
    assert row.reps == 6
    assert row.load_kg is None


async def test_sets_are_logged_in_order(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=8, load_kg=60))
        await session.commit()

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        with pytest.raises(RequestValidationError) as exc:
            await service.log_set(plan, set_in(seeded.exercise_ids[0], 3, reps=8))
        assert ["body", "set_no"] in locs_of(exc)
    assert [row.set_no for row in await logged_rows(app, seeded)] == [1]

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 2, reps=7, load_kg=60))
        await service.log_set(plan, set_in(seeded.exercise_ids[1], 1, seconds=45))
        await session.commit()
    expected = [
        (seeded.exercise_ids[0], 1),
        (seeded.exercise_ids[0], 2),
        (seeded.exercise_ids[1], 1),
    ]
    assert sorted(
        (row.exercise_id, row.set_no) for row in await logged_rows(app, seeded)
    ) == sorted(expected)


async def test_a_logged_set_cannot_be_logged_again(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=8))
        await session.commit()

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        with pytest.raises(RequestValidationError) as exc:
            await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=8))
        assert ["body", "set_no"] in locs_of(exc)
    assert len(await logged_rows(app, seeded)) == 1


async def test_a_reps_exercise_requires_reps_and_no_seconds(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        with pytest.raises(RequestValidationError) as exc:
            await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, seconds=30))
        assert ["body", "reps"] in locs_of(exc)
        assert ["body", "seconds"] in locs_of(exc)
    assert await logged_rows(app, seeded) == []


async def test_a_time_exercise_requires_seconds_and_no_reps(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        with pytest.raises(RequestValidationError) as exc:
            await service.log_set(plan, set_in(seeded.exercise_ids[1], 1, reps=5))
        assert ["body", "seconds"] in locs_of(exc)
        assert ["body", "reps"] in locs_of(exc)


async def test_logging_without_a_session_is_409(app: FastAPI, seeded: Seeded) -> None:
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, Clock(T0))
        plan = await service.plan_for_token(seeded.token)
        with pytest.raises(AppError) as exc:
            await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=8, load_kg=60))
    assert exc.value.status == 409
    assert exc.value.code == "no_session"


async def test_an_exercise_of_another_plan_is_404(app: FastAPI, seeded: Seeded) -> None:
    other = await seed_plan(app)
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        with pytest.raises(NotFoundError) as exc:
            await service.log_set(plan, set_in(other.exercise_ids[0], 1, reps=8))
    assert exc.value.status == 404


async def test_extra_sets_beyond_the_planned_number_are_accepted(
    app: FastAPI, seeded: Seeded
) -> None:
    clock, plan = await started(app, seeded)
    for set_no in (1, 2, 3, 4):
        async with app.state.sessionmaker() as session:
            service = TrackerService(session, clock)
            await service.log_set(plan, set_in(seeded.exercise_ids[0], set_no, reps=8))
            await session.commit()
    assert [row.set_no for row in await logged_rows(app, seeded)] == [1, 2, 3, 4]


async def test_undo_removes_only_the_last_set(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        for set_no in (1, 2):
            await service.log_set(plan, set_in(seeded.exercise_ids[0], set_no, reps=8))
        await service.undo_last_set(plan, seeded.exercise_ids[0])
        await session.commit()
    assert [row.set_no for row in await logged_rows(app, seeded)] == [1]

    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 2, reps=6))
        await session.commit()
    assert [(row.set_no, row.reps) for row in await logged_rows(app, seeded)] == [(1, 8), (2, 6)]


async def test_undo_with_nothing_logged_is_404(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        with pytest.raises(NotFoundError) as exc:
            await service.undo_last_set(plan, seeded.exercise_ids[0])
    assert exc.value.status == 404


async def test_undo_without_a_session_is_409(app: FastAPI, seeded: Seeded) -> None:
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, Clock(T0))
        plan = await service.plan_for_token(seeded.token)
        with pytest.raises(AppError) as exc:
            await service.undo_last_set(plan, seeded.exercise_ids[0])
    assert exc.value.code == "no_session"


async def test_two_exercises_log_independently(app: FastAPI, seeded: Seeded) -> None:
    clock, plan = await started(app, seeded)
    async with app.state.sessionmaker() as session:
        service = TrackerService(session, clock)
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 1, reps=8, load_kg=60))
        await service.log_set(plan, set_in(seeded.exercise_ids[1], 1, seconds=45))
        await service.log_set(plan, set_in(seeded.exercise_ids[0], 2, reps=7, load_kg=60))
        await session.commit()
    expected = sorted(
        [
            (seeded.exercise_ids[0], 1),
            (seeded.exercise_ids[0], 2),
            (seeded.exercise_ids[1], 1),
        ]
    )
    assert (
        sorted((row.exercise_id, row.set_no) for row in await logged_rows(app, seeded)) == expected
    )
