"""The owner's workout insights (spec workout-insights): series, records, weeks, adherence."""

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
from fastapi import FastAPI

from app.models.workout import WorkoutSession, WorkoutSet
from tests.integration.conftest import new_client
from tests.integration.helpers import register
from tests.integration.workout_helpers import Seeded, seed_plan

pytestmark = pytest.mark.integration

URL = "/api/v1/workouts/insights"


def parse(value: str) -> datetime:
    """Read a timestamp from a response; the API serialises UTC with a trailing Z."""
    return datetime.fromisoformat(value)


def iso_week_start(moment: datetime) -> datetime:
    """The Monday 00:00 UTC of the ISO week the moment falls in."""
    day = moment.astimezone(UTC)
    monday = day - timedelta(days=day.weekday())
    return monday.replace(hour=0, minute=0, second=0, microsecond=0)


async def my_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


def exercise(
    name: str,
    *,
    kind: str = "reps",
    sets: int = 2,
    reps_min: int | None = 8,
    reps_max: int | None = 8,
    seconds: int | None = None,
    load_kg: float | None = 60,
) -> dict[str, Any]:
    return {
        "name": name,
        "kind": kind,
        "sets": sets,
        "reps_min": reps_min if kind == "reps" else None,
        "reps_max": reps_max if kind == "reps" else None,
        "seconds": seconds if kind == "time" else None,
        "load_kg": load_kg,
    }


async def add_session(
    app: FastAPI, plan_id: uuid.UUID, at: datetime, *, status: str = "completed"
) -> uuid.UUID:
    async with app.state.sessionmaker() as session:
        row = WorkoutSession(
            plan_id=plan_id,
            status=status,
            started_at=at,
            ended_at=at if status == "completed" else None,
        )
        session.add(row)
        await session.commit()
        return row.id


async def add_set(
    app: FastAPI,
    session_id: uuid.UUID,
    exercise_id: uuid.UUID,
    set_no: int,
    *,
    reps: int | None = None,
    seconds: int | None = None,
    load: float | None = None,
    at: datetime | None = None,
) -> None:
    async with app.state.sessionmaker() as session:
        session.add(
            WorkoutSet(
                session_id=session_id,
                exercise_id=exercise_id,
                set_no=set_no,
                reps=reps,
                seconds=seconds,
                load_kg=None if load is None else Decimal(str(load)),
                logged_at=at or datetime.now(UTC),
            )
        )
        await session.commit()


async def plan_for(
    app: FastAPI, client: httpx.AsyncClient, exercises: list[dict[str, Any]]
) -> Seeded:
    return await seed_plan(app, exercises, user_id=await my_id(client))


async def insights(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(URL)
    assert response.status_code == 200, response.text
    return dict(response.json())


def by_key(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {entry["name_key"]: entry for entry in body["records"]}


async def test_requires_sign_in(app: FastAPI) -> None:
    async with new_client(app) as anon:
        assert (await anon.get(URL)).status_code == 401


async def test_empty_state_has_twelve_zero_weeks(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    await plan_for(app, client, [exercise("Bench press")])

    body = await insights(client)

    assert body["series"] == []
    assert body["records"] == []
    assert body["sessions"] == []
    monday = iso_week_start(datetime.now(UTC))
    expected = [
        (monday - timedelta(weeks=offset)).date().isoformat() for offset in range(11, -1, -1)
    ]
    assert [w["week_start"] for w in body["weeks"]] == expected
    assert [w["sessions"] for w in body["weeks"]] == [0] * 12


async def test_series_groups_by_name_key_and_uses_the_latest_spelling(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    first = await plan_for(app, client, [exercise("Bench Press", sets=2, reps_max=8, load_kg=60)])
    await asyncio.sleep(0.01)
    second = await plan_for(app, client, [exercise("bench  press", sets=2, reps_max=8, load_kg=60)])
    base = datetime.now(UTC) - timedelta(days=3)

    one = await add_session(app, first.plan_id, base)
    await add_set(app, one, first.exercise_ids[0], 1, reps=8, load=60)
    two = await add_session(app, first.plan_id, base + timedelta(days=1))
    await add_set(app, two, first.exercise_ids[0], 1, reps=8, load=60)
    await add_set(app, two, first.exercise_ids[0], 2, reps=3, load=62.5)
    three = await add_session(app, second.plan_id, base + timedelta(days=2))
    await add_set(app, three, second.exercise_ids[0], 1, reps=5, load=65)

    body = await insights(client)

    assert len(body["series"]) == 1
    series = body["series"][0]
    assert series["name_key"] == "bench press"
    assert series["name"] == "bench  press"  # the most recently used spelling
    assert [point["load_kg"] for point in series["points"]] == [60.0, 62.5, 65.0]
    assert [parse(point["at"]) for point in series["points"]] == [
        base,
        base + timedelta(days=1),
        base + timedelta(days=2),
    ]


async def test_sets_without_load_have_no_chart_and_no_record(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    plan = await plan_for(app, client, [exercise("Push-ups", sets=2, reps_max=15, load_kg=None)])
    session = await add_session(app, plan.plan_id, datetime.now(UTC) - timedelta(days=1))
    await add_set(app, session, plan.exercise_ids[0], 1, reps=15)
    await add_set(app, session, plan.exercise_ids[0], 2, reps=12)

    body = await insights(client)

    assert body["series"] == []
    assert body["records"] == []
    assert len(body["sessions"]) == 1
    assert body["sessions"][0]["logged_sets"] == 2


async def test_best_load_and_estimated_one_rep_max(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    plan = await plan_for(app, client, [exercise("Squat", sets=3, reps_min=5, load_kg=100)])
    at = datetime.now(UTC) - timedelta(days=1)
    session = await add_session(app, plan.plan_id, at)
    await add_set(app, session, plan.exercise_ids[0], 1, reps=5, load=100)
    await add_set(app, session, plan.exercise_ids[0], 2, reps=8, load=80)

    body = await insights(client)

    assert len(body["records"]) == 1
    record = body["records"][0]
    assert (record["name"], record["name_key"], record["kind"]) == ("Squat", "squat", "reps")
    assert record["best_load"] == {
        "load_kg": 100.0,
        "reps": 5,
        "seconds": None,
        "at": record["best_load"]["at"],
    }
    assert parse(record["best_load"]["at"]) == at
    assert record["estimated_1rm"] == {
        "load_kg": 100.0,
        "reps": 5,
        "value_kg": 116.7,
        "at": record["estimated_1rm"]["at"],
    }
    assert parse(record["estimated_1rm"]["at"]) == at
    assert record["longest_time"] is None


async def test_high_reps_never_get_an_estimated_one_rep_max(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    plan = await plan_for(
        app, client, [exercise("Curls", sets=1, reps_min=15, reps_max=15, load_kg=20)]
    )
    session = await add_session(app, plan.plan_id, datetime.now(UTC) - timedelta(days=1))
    await add_set(app, session, plan.exercise_ids[0], 1, reps=15, load=20)

    body = await insights(client)

    record = by_key(body)["curls"]
    assert record["best_load"]["load_kg"] == 20.0
    assert record["best_load"]["reps"] == 15
    assert record["estimated_1rm"] is None


async def test_time_exercise_records_the_longest_time(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    plan = await plan_for(
        app, client, [exercise("Plank", kind="time", sets=3, seconds=45, load_kg=None)]
    )
    first = await add_session(app, plan.plan_id, datetime.now(UTC) - timedelta(days=2))
    await add_set(app, first, plan.exercise_ids[0], 1, seconds=45)
    at = datetime.now(UTC) - timedelta(days=1)
    second = await add_session(app, plan.plan_id, at)
    await add_set(app, second, plan.exercise_ids[0], 1, seconds=60)
    await add_set(app, second, plan.exercise_ids[0], 2, seconds=50)

    body = await insights(client)

    assert body["series"] == []  # no added load, no load chart
    record = by_key(body)["plank"]
    assert record["kind"] == "time"
    assert record["longest_time"]["seconds"] == 60
    assert parse(record["longest_time"]["at"]) == at
    assert record["best_load"] is None
    assert record["estimated_1rm"] is None


async def test_weeks_count_completed_sessions_and_keep_zero_weeks(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    plan = await plan_for(app, client, [exercise("Bench press")])
    monday = iso_week_start(datetime.now(UTC))
    two_weeks_ago = monday - timedelta(weeks=2)
    old = monday - timedelta(weeks=20)

    for hours in (9, 10, 11):
        session = await add_session(
            app, plan.plan_id, two_weeks_ago + timedelta(days=1, hours=hours)
        )
        await add_set(app, session, plan.exercise_ids[0], 1, reps=8, load=60)
    await add_session(app, plan.plan_id, monday + timedelta(minutes=1))
    await add_session(app, plan.plan_id, monday + timedelta(minutes=2), status="in_progress")
    long_ago = await add_session(app, plan.plan_id, old)
    await add_set(app, long_ago, plan.exercise_ids[0], 1, reps=8, load=50)

    body = await insights(client)

    weeks = {w["week_start"]: w["sessions"] for w in body["weeks"]}
    assert len(body["weeks"]) == 12
    assert weeks[two_weeks_ago.date().isoformat()] == 3
    assert weeks[(monday - timedelta(weeks=1)).date().isoformat()] == 0
    assert weeks[monday.date().isoformat()] == 1  # the in-progress session is not counted
    assert old.date().isoformat() not in weeks
    assert sum(weeks.values()) == 4
    # The old completed session is still part of the history beyond the 12-week chart.
    assert len(body["sessions"]) == 5
    assert len(body["series"][0]["points"]) == 4


async def test_adherence_per_completed_session(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    plan = await plan_for(
        app,
        client,
        [
            exercise("Bench press", sets=5, reps_min=8, reps_max=10, load_kg=60),
            exercise("Squat", sets=5, reps_min=5, reps_max=8, load_kg=100),
            exercise("Plank", kind="time", sets=5, seconds=45, load_kg=None),
        ],
    )
    bench, squat, plank = plan.exercise_ids
    at = datetime.now(UTC) - timedelta(hours=2)
    session = await add_session(app, plan.plan_id, at)
    for set_no, reps in enumerate([8, 8, 7, 7, 8], start=1):
        await add_set(app, session, bench, set_no, reps=reps, load=60)
    for set_no, reps in enumerate([5, 5, 5, 5, 4], start=1):
        await add_set(app, session, squat, set_no, reps=reps, load=100)
    for set_no in (1, 2, 3):
        await add_set(app, session, plank, set_no, seconds=30)

    body = await insights(client)

    assert len(body["sessions"]) == 1
    entry = body["sessions"][0]
    assert entry["session_id"] == str(session)
    assert entry["plan_title"] == "Push day"
    assert parse(entry["at"]) == at
    assert (entry["planned_sets"], entry["logged_sets"], entry["below_target"]) == (15, 13, 6)


async def test_sessions_are_listed_most_recent_first_and_in_progress_is_ignored(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    plan = await plan_for(app, client, [exercise("Bench press")])
    now = datetime.now(UTC)
    older = await add_session(app, plan.plan_id, now - timedelta(days=2))
    newer = await add_session(app, plan.plan_id, now - timedelta(days=1))
    running = await add_session(app, plan.plan_id, now, status="in_progress")
    for session_id in (older, newer):
        await add_set(app, session_id, plan.exercise_ids[0], 1, reps=8, load=60)
    await add_set(app, running, plan.exercise_ids[0], 1, reps=1, load=200)

    body = await insights(client)

    assert [s["session_id"] for s in body["sessions"]] == [str(newer), str(older)]
    # The in-progress set counts only once its session is finished.
    assert [point["load_kg"] for point in body["series"][0]["points"]] == [60.0, 60.0]
    assert by_key(body)["bench press"]["best_load"]["load_kg"] == 60.0


async def test_two_users_each_see_only_their_own_insights(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client, "a@example.com")
    mine = await plan_for(app, client, [exercise("Bench press", load_kg=60)])
    at = datetime.now(UTC) - timedelta(days=1)
    session = await add_session(app, mine.plan_id, at)
    await add_set(app, session, mine.exercise_ids[0], 1, reps=8, load=60)

    async with new_client(app) as other:
        await register(other, "b@example.com")
        theirs = await plan_for(app, other, [exercise("Bench press", load_kg=110)])
        their_session = await add_session(app, theirs.plan_id, at)
        await add_set(app, their_session, theirs.exercise_ids[0], 1, reps=5, load=110)

        their_body = await insights(other)
        assert [point["load_kg"] for point in their_body["series"][0]["points"]] == [110.0]
        assert by_key(their_body)["bench press"]["best_load"]["load_kg"] == 110.0
        assert [s["session_id"] for s in their_body["sessions"]] == [str(their_session)]

    body = await insights(client)
    assert [point["load_kg"] for point in body["series"][0]["points"]] == [60.0]
    assert by_key(body)["bench press"]["best_load"]["load_kg"] == 60.0
    assert [s["session_id"] for s in body["sessions"]] == [str(session)]
