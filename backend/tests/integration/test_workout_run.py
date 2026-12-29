"""End-to-end workout draft runs (spec workout-drafting): credits, parts and the catalog."""

import uuid
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.core.settings import Settings
from app.models.chat import AgentRun
from app.models.credits import CreditTransaction
from tests.integration.helpers import register, set_balance
from tests.integration.runs_helpers import (
    balance,
    messages_of,
    new_conversation,
    post_input,
    runs_of,
)

pytestmark = pytest.mark.integration

DESCRIPTION = "Bench press 4x8 at 60 kg, pull-ups 3x max, plank 3x45s"


def draft_input(description: str = DESCRIPTION) -> dict[str, Any]:
    return {"description": description}


async def user_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


async def latest_run(app: FastAPI, conversation_id: str) -> AgentRun:
    async with app.state.sessionmaker() as session:
        result = await session.execute(
            select(AgentRun)
            .where(AgentRun.conversation_id == uuid.UUID(conversation_id))
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        )
        return result.scalar_one()


async def ledger(app: FastAPI, run_id: uuid.UUID) -> list[tuple[str, int]]:
    async with app.state.sessionmaker() as session:
        rows = (
            await session.execute(
                select(CreditTransaction.type, CreditTransaction.amount)
                .where(CreditTransaction.run_id == run_id)
                .order_by(CreditTransaction.created_at)
            )
        ).all()
        return [(t, a) for t, a in rows]


def find_max_length(schema: object) -> int | None:
    """The `maxLength` of the description field wherever the union puts it in the schema."""
    if isinstance(schema, dict):
        mapping = cast(dict[str, Any], schema)
        if mapping.get("title") == "Description" and isinstance(mapping.get("maxLength"), int):
            return int(cast(int, mapping["maxLength"]))
        return next(
            (found for value in mapping.values() if (found := find_max_length(value)) is not None),
            None,
        )
    if isinstance(schema, list):
        items = cast(list[object], schema)
        return next(
            (found for value in items if (found := find_max_length(value)) is not None), None
        )
    return None


def output_of(run: AgentRun) -> dict[str, Any]:
    assert run.output is not None
    return run.output


async def test_draft_run_debits_and_stores_the_draft(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    await set_balance(app, uid, 5)
    conv = await new_conversation(client, agent_id="workout")

    r = await post_input(client, conv, draft_input())
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()

    run = await latest_run(app, conv)
    assert run.status == "succeeded"
    assert run.agent_id == "workout"
    assert run.input == {"kind": "draft", "description": DESCRIPTION}
    output = output_of(run)
    draft = output
    assert draft["title"] == "Workout"
    assert [exercise["name"] for exercise in draft["exercises"]] == [
        "Bench press",
        "pull-ups",
        "plank",
    ]
    assert draft["remarks"] == []
    assert await ledger(app, run.id) == [("run_debit", -1)]
    assert await balance(client) == 4

    message = [m for m in await messages_of(app, conv) if m.role == "assistant"][-1]
    parts = [part for part in message.parts if part.get("type", "").startswith("data-")]
    assert [part["type"] for part in parts] == ["data-workout-draft"]
    data = parts[0]["data"]
    assert data["run_id"] == str(run.id)
    assert data["draft"] == draft
    assert data["remarks"] == []
    assert [item["field"] for item in data["missing"]] == ["reps_min"]
    assert data["missing"][0]["exercise"] == 1
    assert not any(part["type"] == "data-artifact" for part in message.parts)

    detail = (await client.get(f"/api/v1/conversations/{conv}")).json()
    assert detail["title"] == f"Workout · {DESCRIPTION}"


async def test_draft_run_title_is_the_first_line(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await new_conversation(client, agent_id="workout")
    description = "Push day\nbench 4x8, dips 3x10"

    r = await post_input(client, conv, draft_input(description))
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()

    detail = (await client.get(f"/api/v1/conversations/{conv}")).json()
    assert detail["title"] == "Workout · Push day"
    assert output_of(await latest_run(app, conv))["title"] == "Push day"


async def test_not_a_workout_is_refunded(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    await set_balance(app, uid, 5)
    conv = await new_conversation(client, agent_id="workout")

    r = await post_input(client, conv, draft_input("write me a poem about autumn"))
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()

    run = await latest_run(app, conv)
    assert run.status == "failed"
    assert run.error_code == "not_a_workout"
    assert run.output is None
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert await balance(client) == 5
    message = [m for m in await messages_of(app, conv) if m.role == "assistant"][-1]
    assert not any(part.get("type", "").startswith("data-") for part in message.parts), (
        "a failed draft attaches no card"
    )


async def test_too_long_description_is_422_before_any_debit(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    await set_balance(app, uid, 5)
    conv = await new_conversation(client, agent_id="workout")

    r = await post_input(client, conv, draft_input("x" * 4001))

    assert r.status_code == 422
    body = r.json()
    assert body["code"] == "validation_error"
    locs = [error["loc"] for error in body["errors"]]
    assert ["body", "input", "description"] in locs
    assert "x" * 100 not in r.text
    assert await runs_of(app, conv) == []
    assert await balance(client) == 5


async def test_no_credits_is_402_and_persists_nothing(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    await set_balance(app, uid, 0)
    conv = await new_conversation(client, agent_id="workout")

    r = await post_input(client, conv, draft_input())

    assert r.status_code == 402
    assert r.json()["code"] == "insufficient_credits"
    assert await runs_of(app, conv) == []


async def test_workout_is_listed_with_configured_cost(settings: Settings) -> None:
    from app.api.deps import get_current_user
    from app.main import create_app

    configured = settings.model_copy(update={"credits_workout_draft_cost": 2})
    app = create_app(configured)
    app.dependency_overrides[get_current_user] = lambda: object()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as c:
        response = await c.get("/api/v1/agents")
    assert response.status_code == 200
    by_id = {a["id"]: a for a in response.json()}
    assert "prospect-generator" not in by_id
    workout = by_id["workout"]
    assert workout["credit_cost"] == 2
    assert workout["cost_unit_size"] == 1
    assert workout["action_costs"] == {}
    assert find_max_length(workout["input_schema"]) == 4000
