"""Helpers of the workout tracker tests: a seeded plan and the injected clock."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from fastapi import FastAPI
from sqlalchemy import select

from app.models.chat import Conversation
from app.models.workout import WorkoutPlan, WorkoutSession, WorkoutSet
from app.modules.workouts.schemas import SavedPlanIn
from app.modules.workouts.service import WorkoutService
from app.modules.workouts.tracker import TrackerService
from tests.integration.helpers import make_user
from tests.integration.runs_helpers import insert_succeeded_run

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


async def seed_plan(
    app: FastAPI,
    exercises: list[dict[str, Any]] | None = None,
    *,
    user_id: uuid.UUID | None = None,
) -> Seeded:
    """A saved plan with its exercises, created through the real save path.

    Each call creates a fresh user unless `user_id` gives an existing one.
    """
    chosen = EXERCISES if exercises is None else exercises
    uid = (
        user_id
        if user_id is not None
        else await make_user(app, email=f"{uuid.uuid4()}@example.com")
    )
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


async def log_set_row(
    app: FastAPI,
    session_id: uuid.UUID,
    exercise_id: uuid.UUID,
    set_no: int = 1,
    *,
    reps: int | None = 8,
    seconds: int | None = None,
    load: Decimal | None = Decimal("60"),
) -> uuid.UUID:
    """Insert a logged set directly, to set up a state (no order validation)."""
    async with app.state.sessionmaker() as session:
        row = WorkoutSet(
            session_id=session_id,
            exercise_id=exercise_id,
            set_no=set_no,
            reps=reps,
            seconds=seconds,
            load_kg=load,
            logged_at=T0,
        )
        session.add(row)
        await session.commit()
        return row.id


async def sets_of(app: FastAPI, session_id: uuid.UUID) -> list[WorkoutSet]:
    async with app.state.sessionmaker() as session:
        rows = await session.execute(
            select(WorkoutSet)
            .where(WorkoutSet.session_id == session_id)
            .order_by(WorkoutSet.exercise_id, WorkoutSet.set_no)
        )
        return list(rows.scalars())


async def current_session_of(app: FastAPI, plan_id: uuid.UUID) -> WorkoutSession:
    return (await sessions_of(app, plan_id))[-1]
