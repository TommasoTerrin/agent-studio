"""Saving a workout draft as a plan (spec workout-plans): source checks, validation, idempotency."""

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select

from app.models.chat import AgentRun
from app.models.workout import WorkoutExercise, WorkoutPlan
from tests.integration.conftest import new_client
from tests.integration.helpers import register, set_balance
from tests.integration.runs_helpers import insert_succeeded_run

pytestmark = pytest.mark.integration

DRAFT: dict[str, Any] = {
    "title": "Push day",
    "exercises": [
        {
            "name": "Bench press",
            "kind": "reps",
            "sets": 4,
            "reps_min": 8,
            "reps_max": 8,
            "load_kg": 60,
        },
        {"name": "Pull-ups", "kind": "reps", "sets": 3, "reps_min": 8},
        {"name": "Plank", "kind": "time", "sets": 3, "seconds": 45},
    ],
    "remarks": [],
}

PLAN: dict[str, Any] = {
    "title": "Push day",
    "exercises": [
        {
            "name": "Bench press",
            "kind": "reps",
            "sets": 4,
            "reps_min": 8,
            "reps_max": 8,
            "load_kg": 60,
        },
        {"name": "Pull-ups", "kind": "reps", "sets": 3, "reps_min": 8},
        {"name": "Plank", "kind": "time", "sets": 3, "seconds": 45},
    ],
}


async def user_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


async def seed_draft(
    app: FastAPI,
    uid: uuid.UUID,
    output: dict[str, Any] | None = None,
    status: str = "succeeded",
    agent_id: str = "workout",
) -> uuid.UUID:
    """A workout conversation with one draft run in the given state."""
    async with app.state.sessionmaker() as session:
        conversation_id = await build_conversation(session, uid, agent_id)
        run = AgentRun(
            user_id=uid,
            conversation_id=conversation_id,
            agent_id=agent_id,
            status=status,
            input={"kind": "draft", "description": "bench 4x8, pull-ups 3x8, plank 3x45s"},
            output=None if status != "succeeded" else (DRAFT if output is None else output),
            error_code="not_a_workout" if status == "failed" else None,
        )
        session.add(run)
        await session.commit()
        return run.id


async def build_conversation(session: Any, uid: uuid.UUID, agent_id: str) -> uuid.UUID:
    from app.models.chat import Conversation

    conversation = Conversation(user_id=uid, agent_id=agent_id, title="Workout · Push day")
    session.add(conversation)
    await session.flush()
    return conversation.id


async def plans_of(app: FastAPI, uid: uuid.UUID) -> list[WorkoutPlan]:
    async with app.state.sessionmaker() as session:
        rows = await session.execute(select(WorkoutPlan).where(WorkoutPlan.user_id == uid))
        return list(rows.scalars())


def save_body(run_id: uuid.UUID | str, plan: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"draft_run_id": str(run_id), "plan": PLAN if plan is None else plan}


async def test_save_creates_plan_and_link_without_charging(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    await set_balance(app, uid, 5)
    run_id = await seed_draft(app, uid)

    r = await client.post("/api/v1/workouts", json=save_body(run_id))

    assert r.status_code == 201
    body = r.json()
    assert body["title"] == "Push day"
    assert body["exercise_count"] == 3
    token = str(body["link"]).removeprefix("/w/")
    assert body["link"] == f"/w/{token}"
    assert len(token) >= 43  # 256 bits, base64url
    assert "user" not in body and "source_run_id" in body
    assert await _balance(client) == 5
    assert await _runs(app, uid) == 1, "saving creates no run"
    (plan,) = await plans_of(app, uid)
    assert str(plan.id) == body["id"]
    assert plan.token == token
    assert plan.source_run_id == run_id
    assert plan.title == "Push day"


async def _balance(client: httpx.AsyncClient) -> int:
    return int((await client.get("/api/v1/credits")).json()["balance"])


async def _runs(app: FastAPI, uid: uuid.UUID) -> int:
    async with app.state.sessionmaker() as session:
        return int(
            (
                await session.execute(
                    select(func.count()).select_from(AgentRun).where(AgentRun.user_id == uid)
                )
            ).scalar_one()
        )


async def test_saved_exercises_keep_order_positions_and_name_keys(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)
    edited = {
        "title": "  Push day A  ",
        "exercises": [
            {
                "name": "  Panca   piana ",
                "notes": "  slow tempo  ",
                "kind": "reps",
                "sets": 5,
                "reps_min": 6,
                "reps_max": 8,
                "load_kg": 62.5,
                "rest_s": 120,
            },
            {"name": "Pull-ups", "kind": "reps", "sets": 3, "reps_min": 10, "load_kg": 0},
            {"name": "Plank", "kind": "time", "sets": 3, "seconds": 60, "notes": None},
        ],
    }

    r = await client.post("/api/v1/workouts", json=save_body(run_id, edited))

    assert r.status_code == 201
    assert r.json()["title"] == "Push day A"
    async with app.state.sessionmaker() as session:
        rows = (
            await session.execute(
                select(WorkoutExercise)
                .join(WorkoutPlan)
                .where(WorkoutPlan.source_run_id == run_id)
                .order_by(WorkoutExercise.position)
            )
        ).scalars()
        exercises = list(rows)
    assert [e.position for e in exercises] == [1, 2, 3]
    assert exercises[0].name == "Panca   piana"
    assert exercises[0].name_key == "panca piana"
    assert exercises[0].notes == "slow tempo"
    assert exercises[0].load_kg is not None and float(exercises[0].load_kg) == 62.5
    assert exercises[0].rest_s == 120
    assert exercises[1].name_key == "pull-ups"
    assert exercises[1].load_kg is not None and float(exercises[1].load_kg) == 0
    assert exercises[2].seconds == 60
    assert exercises[2].notes is None


async def test_foreign_draft_is_404_and_creates_no_plan(app: FastAPI) -> None:
    async with new_client(app) as owner, new_client(app) as other:
        await register(owner, "a@example.com")
        await register(other, "b@example.com")
        uid = await user_id(owner)
        run_id = await seed_draft(app, uid)

        r = await other.post("/api/v1/workouts", json=save_body(run_id))

        assert r.status_code == 404
        assert r.json()["code"] == "not_found"
        assert await plans_of(app, uid) == []


async def test_unknown_draft_is_404(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.post("/api/v1/workouts", json=save_body(uuid.uuid4()))
    assert r.status_code == 404
    assert r.json()["code"] == "not_found"


@pytest.mark.parametrize("status", ["failed", "running"])
async def test_unfinished_draft_is_422_invalid_source_run(
    app: FastAPI, client: httpx.AsyncClient, status: str
) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid, status=status)

    r = await client.post("/api/v1/workouts", json=save_body(run_id))

    assert r.status_code == 422
    assert r.json()["code"] == "invalid_source_run"
    assert await plans_of(app, uid) == []


async def test_screening_run_is_422_invalid_source_run(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    async with app.state.sessionmaker() as session:
        run = await insert_succeeded_run(
            session,
            uid,
            await build_conversation(session, uid, "job-screening"),
            {"postings": [{"text": "x" * 40, "label": "Acme"}]},
            {"postings": []},
        )
        await session.commit()
        run_id = run.id

    r = await client.post("/api/v1/workouts", json=save_body(run_id))

    assert r.status_code == 422
    assert r.json()["code"] == "invalid_source_run"


async def test_draft_with_another_kind_is_422_invalid_source_run(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)
    async with app.state.sessionmaker() as session:
        run = await session.get(AgentRun, run_id)
        assert run is not None
        run.input = {"kind": "other", "description": "x"}
        await session.commit()

    r = await client.post("/api/v1/workouts", json=save_body(run_id))

    assert r.status_code == 422
    assert r.json()["code"] == "invalid_source_run"


async def test_missing_value_is_422_naming_the_field(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    draft = {
        **DRAFT,
        "exercises": [
            DRAFT["exercises"][0],
            {"name": "Pull-ups", "kind": "reps"},
            DRAFT["exercises"][2],
        ],
    }
    run_id = await seed_draft(app, uid, output=draft)
    plan = {
        "title": "Push day",
        "exercises": [
            DRAFT["exercises"][0],
            {"name": "Pull-ups", "kind": "reps", "sets": 3},
            DRAFT["exercises"][2],
        ],
    }

    r = await client.post("/api/v1/workouts", json=save_body(run_id, plan))

    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    assert ["body", "plan", "exercises", 1, "reps_min"] in [
        error["loc"] for error in body["errors"]
    ]
    assert await plans_of(app, uid) == []


async def test_extra_exercise_is_422(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)
    plan = {
        "title": "Push day",
        "exercises": [
            *PLAN["exercises"],
            {"name": "Dips", "kind": "reps", "sets": 3, "reps_min": 8},
        ],
    }

    r = await client.post("/api/v1/workouts", json=save_body(run_id, plan))

    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert await plans_of(app, uid) == []


async def test_changed_kind_is_422(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)
    plan = {
        "title": "Push day",
        "exercises": [
            PLAN["exercises"][0],
            PLAN["exercises"][1],
            {"name": "Plank", "kind": "reps", "sets": 3, "reps_min": 8},
        ],
    }

    r = await client.post("/api/v1/workouts", json=save_body(run_id, plan))

    assert r.status_code == 422
    locs = [error["loc"] for error in r.json()["errors"]]
    assert ["body", "plan", "exercises", 2, "kind"] in locs
    assert await plans_of(app, uid) == []


async def test_out_of_limits_is_422(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)
    plan = {
        "title": "Push day",
        "exercises": [
            {**PLAN["exercises"][0], "sets": 21},
            PLAN["exercises"][1],
            PLAN["exercises"][2],
        ],
    }

    r = await client.post("/api/v1/workouts", json=save_body(run_id, plan))

    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"
    assert await plans_of(app, uid) == []


async def test_unknown_plan_field_is_422(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)

    r = await client.post(
        "/api/v1/workouts", json={"draft_run_id": str(run_id), "plan": {**PLAN, "remarks": []}}
    )

    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"


async def test_double_save_returns_the_existing_plan(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    run_id = await seed_draft(app, uid)

    first = await client.post("/api/v1/workouts", json=save_body(run_id))
    second = await client.post(
        "/api/v1/workouts", json=save_body(run_id, {**PLAN, "title": "Another title"})
    )

    assert first.status_code == 201
    assert second.status_code == 200
    assert second.json() == first.json()
    plans = await plans_of(app, uid)
    assert len(plans) == 1
    assert plans[0].title == "Push day"
