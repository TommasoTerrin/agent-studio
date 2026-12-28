"""The anonymous tracker API (spec workout-tracking): token access, state, writes, CSRF."""

import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.models.chat import Conversation
from tests.integration.conftest import new_client
from tests.integration.helpers import register
from tests.integration.runs_helpers import insert_succeeded_run
from tests.integration.workout_helpers import (
    EXERCISES,
    Seeded,
    log_set_row,
    seed_plan,
    sessions_of,
)

pytestmark = pytest.mark.integration


@pytest.fixture
async def seeded(app: FastAPI) -> Seeded:
    return await seed_plan(app)


def url(token: str, suffix: str = "") -> str:
    return f"/api/v1/public/workouts/{token}{suffix}"


async def anonymous(app: FastAPI) -> httpx.AsyncClient:
    """A phone with no session cookie (still sending the app Origin, as the browser would)."""
    return new_client(app)


async def test_valid_link_needs_no_cookie_and_shows_the_plan(app: FastAPI, seeded: Seeded) -> None:
    async with await anonymous(app) as phone:
        r = await phone.get(url(seeded.token))

    assert r.status_code == 200
    body = r.json()
    assert body["title"] == "Push day"
    assert body["session"] is None
    bench, plank = body["exercises"]
    assert (bench["name"], bench["kind"], bench["sets"]) == ("Bench press", "reps", 2)
    assert (bench["reps_min"], bench["load_kg"]) == (8, 60.0)
    assert bench["logged"] == []
    assert bench["last_time"] is None
    assert bench["next"] == {"set_no": 1, "reps": 8, "seconds": None, "load_kg": 60.0}
    assert (plank["name"], plank["kind"], plank["seconds"]) == ("Plank", "time", 45)
    assert plank["next"] == {"set_no": 1, "reps": None, "seconds": 45, "load_kg": None}


def keys_of(mapping: dict[str, Any]) -> set[str]:
    return set(mapping)


async def test_the_response_exposes_nothing_else(app: FastAPI, seeded: Seeded) -> None:
    other = await seed_plan(app)
    async with await anonymous(app) as phone:
        r = await phone.get(url(seeded.token))

    body = r.json()
    assert keys_of(body) == {"title", "exercises", "session"}
    assert keys_of(body["exercises"][0]) == {
        "id",
        "name",
        "notes",
        "kind",
        "sets",
        "reps_min",
        "reps_max",
        "seconds",
        "load_kg",
        "rest_s",
        "logged",
        "next",
        "last_time",
    }
    text = r.text
    assert seeded.token not in text
    assert str(seeded.user_id) not in text
    assert "@example.com" not in text
    assert other.token not in text
    assert str(other.plan_id) not in text
    assert str(seeded.plan_id) not in text
    assert "sessions" not in body


async def saved_plan_for(app: FastAPI, client: httpx.AsyncClient) -> tuple[str, str]:
    """Save a plan for the signed-in user through the API: `(plan_id, token)`."""
    await register(client)
    uid = uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])
    async with app.state.sessionmaker() as session:
        conversation = Conversation(user_id=uid, agent_id="workout", title="t")
        session.add(conversation)
        await session.flush()
        run = await insert_succeeded_run(
            session,
            uid,
            conversation.id,
            {"kind": "draft", "description": "bench 2x8 at 60 kg, plank 2x45s"},
            {"title": "Push day", "exercises": EXERCISES, "remarks": []},
            agent_id="workout",
        )
        await session.commit()
    created = await client.post(
        "/api/v1/workouts",
        json={"draft_run_id": str(run.id), "plan": {"title": "Push day", "exercises": EXERCISES}},
    )
    assert created.status_code == 201
    return created.json()["id"], created.json()["link"].removeprefix("/w/")


async def test_unknown_and_revoked_tokens_give_identical_404(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    plan_id, old = await saved_plan_for(app, client)
    new = (
        (await client.post(f"/api/v1/workouts/{plan_id}/token")).json()["link"].removeprefix("/w/")
    )

    async with await anonymous(app) as phone:
        revoked = await phone.get(url(old))
        unknown = await phone.get(url("never-existed"))
        revoked_post = await phone.post(url(old, "/session"))
        working = await phone.get(url(new))

    assert revoked.status_code == unknown.status_code == 404
    assert revoked.content == unknown.content
    assert revoked_post.status_code == 404
    assert revoked_post.content == revoked.content
    assert working.status_code == 200


async def test_start_resume_log_undo_and_finish(app: FastAPI, seeded: Seeded) -> None:
    bench = seeded.exercise_ids[0]
    async with await anonymous(app) as phone:
        started = await phone.post(url(seeded.token, "/session"))
        assert started.status_code == 200
        first_started_at = started.json()["session"]["started_at"]
        resumed = await phone.post(url(seeded.token, "/session"))
        assert resumed.json()["session"]["started_at"] == first_started_at

        logged = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 8, "load_kg": 60},
        )
        assert logged.status_code == 200
        exercise = logged.json()["exercises"][0]
        assert exercise["logged"] == [{"set_no": 1, "reps": 8, "seconds": None, "load_kg": 60.0}]
        assert exercise["next"] == {"set_no": 2, "reps": 8, "seconds": None, "load_kg": 60.0}

        reloaded = await phone.get(url(seeded.token))
        assert reloaded.json()["exercises"][0]["logged"] == exercise["logged"]

        undone = await phone.delete(
            url(seeded.token, "/session/sets/last"), params={"exercise_id": str(bench)}
        )
        assert undone.status_code == 200
        assert undone.json()["exercises"][0]["logged"] == []

        await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 6, "load_kg": 62.5},
        )
        finished = await phone.post(url(seeded.token, "/session/finish"))
        assert finished.status_code == 200
        body = finished.json()
        assert body["session"] is None
        assert body["exercises"][0]["last_time"] == {
            "set_no": 1,
            "reps": 6,
            "seconds": None,
            "load_kg": 62.5,
        }
        assert body["exercises"][0]["logged"] == []

    sessions = await sessions_of(app, seeded.plan_id)
    assert len(sessions) == 1
    assert sessions[0].status == "completed"
    assert sessions[0].ended_at is not None


async def test_finishing_an_empty_session_discards_it(app: FastAPI, seeded: Seeded) -> None:
    async with await anonymous(app) as phone:
        await phone.post(url(seeded.token, "/session"))
        r = await phone.post(url(seeded.token, "/session/finish"))
    assert r.json()["session"] is None
    assert await sessions_of(app, seeded.plan_id) == []


async def test_logging_without_a_session_is_409(app: FastAPI, seeded: Seeded) -> None:
    async with await anonymous(app) as phone:
        r = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(seeded.exercise_ids[0]), "set_no": 1, "reps": 8},
        )
    assert r.status_code == 409
    assert r.json()["code"] == "no_session"


async def test_out_of_order_and_out_of_limits_are_422(app: FastAPI, seeded: Seeded) -> None:
    bench = seeded.exercise_ids[0]
    async with await anonymous(app) as phone:
        await phone.post(url(seeded.token, "/session"))
        out_of_order = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 2, "reps": 8},
        )
        too_many = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 101},
        )
        wrong_kind = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(seeded.exercise_ids[1]), "set_no": 1, "reps": 8},
        )
        unknown_exercise = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(uuid.uuid4()), "set_no": 1, "reps": 8},
        )

    assert out_of_order.status_code == 422
    assert out_of_order.json()["code"] == "validation_error"
    assert ["body", "set_no"] in [e["loc"] for e in out_of_order.json()["errors"]]
    assert too_many.status_code == 422
    assert wrong_kind.status_code == 422
    assert unknown_exercise.status_code == 404


async def test_foreign_origin_write_is_403_and_logs_nothing(app: FastAPI, seeded: Seeded) -> None:
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Origin": "https://evil.example"},
    ) as evil:
        started = await evil.post(url(seeded.token, "/session"))
    assert started.status_code == 403
    assert started.json()["code"] == "csrf_failed"
    assert await sessions_of(app, seeded.plan_id) == []


async def test_logged_set_prefills_the_next_from_the_last_logged(
    app: FastAPI, seeded: Seeded
) -> None:
    bench = seeded.exercise_ids[0]
    async with await anonymous(app) as phone:
        await phone.post(url(seeded.token, "/session"))
        first = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 8, "load_kg": 60},
        )
        assert first.json()["exercises"][0]["next"]["set_no"] == 2
        second = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 2, "reps": 10, "load_kg": 55},
        )
    exercise = second.json()["exercises"][0]
    assert exercise["next"] == {"set_no": 3, "reps": 10, "seconds": None, "load_kg": 55.0}


async def test_planned_sets_are_prefilled_from_the_plan_not_the_last_set(
    app: FastAPI, seeded: Seeded
) -> None:
    """After 6 reps at 50 kg on set 1 of a 2x8 at 60 kg, set 2 still offers 8 at 60 kg."""
    bench = seeded.exercise_ids[0]
    async with await anonymous(app) as phone:
        await phone.post(url(seeded.token, "/session"))
        r = await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 6, "load_kg": 50},
        )
    assert r.json()["exercises"][0]["next"] == {
        "set_no": 2,
        "reps": 8,
        "seconds": None,
        "load_kg": 60.0,
    }


async def test_overlong_token_is_the_same_404(app: FastAPI, seeded: Seeded) -> None:
    async with await anonymous(app) as phone:
        overlong = await phone.get(url("x" * 200))
        unknown = await phone.get(url("no-such-token"))
    assert overlong.status_code == 404
    assert overlong.json() == unknown.json()


async def test_last_time_comes_from_the_most_recent_completed_session(
    app: FastAPI, seeded: Seeded
) -> None:
    bench = seeded.exercise_ids[0]
    plank = seeded.exercise_ids[1]
    async with await anonymous(app) as phone:
        await phone.post(url(seeded.token, "/session"))
        await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 8, "load_kg": 60},
        )
        await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(plank), "set_no": 1, "seconds": 40},
        )
        await phone.post(url(seeded.token, "/session/finish"))
        await phone.post(url(seeded.token, "/session"))
        await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 5, "load_kg": 65},
        )
        await phone.post(url(seeded.token, "/session/finish"))
        r = await phone.get(url(seeded.token))

    body = r.json()
    assert body["exercises"][0]["last_time"] == {
        "set_no": 1,
        "reps": 5,
        "seconds": None,
        "load_kg": 65.0,
    }
    assert body["exercises"][1]["last_time"] is None


async def test_a_session_left_open_is_closed_when_the_tracker_is_opened(
    app: FastAPI, seeded: Seeded
) -> None:
    from datetime import UTC, datetime, timedelta

    from app.models.workout import WorkoutSession

    async with app.state.sessionmaker() as session:
        stale = WorkoutSession(
            plan_id=seeded.plan_id,
            status="in_progress",
            started_at=datetime.now(UTC) - timedelta(hours=30),
        )
        session.add(stale)
        await session.commit()
    await log_set_row(app, stale.id, seeded.exercise_ids[0])

    async with await anonymous(app) as phone:
        r = await phone.get(url(seeded.token))

    body = r.json()
    assert body["session"] is None
    assert body["exercises"][0]["last_time"] is not None
    assert body["exercises"][0]["last_time"]["reps"] == 8
    sessions = await sessions_of(app, seeded.plan_id)
    assert [(s.status, s.ended_at is not None) for s in sessions] == [("completed", True)]


async def test_a_lock_left_open_without_sets_is_discarded(app: FastAPI, seeded: Seeded) -> None:
    from datetime import UTC, datetime, timedelta

    from app.models.workout import WorkoutSession

    async with app.state.sessionmaker() as session:
        stale = WorkoutSession(
            plan_id=seeded.plan_id,
            status="in_progress",
            started_at=datetime.now(UTC) - timedelta(hours=30),
        )
        session.add(stale)
        await session.commit()

    async with await anonymous(app) as phone:
        r = await phone.get(url(seeded.token))

    assert r.json()["session"] is None
    assert await sessions_of(app, seeded.plan_id) == []


async def test_a_logged_set_survives_a_reload_mid_session(app: FastAPI, seeded: Seeded) -> None:
    bench = seeded.exercise_ids[0]
    async with await anonymous(app) as phone:
        await phone.post(url(seeded.token, "/session"))
        await phone.post(
            url(seeded.token, "/session/sets"),
            json={"exercise_id": str(bench), "set_no": 1, "reps": 8, "load_kg": 60},
        )
    async with await anonymous(app) as other_phone:
        r = await other_phone.get(url(seeded.token))
    assert r.json()["session"] is not None
    assert [item["set_no"] for item in r.json()["exercises"][0]["logged"]] == [1]
