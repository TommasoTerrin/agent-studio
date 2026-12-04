import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.chat import AgentRun, Message
from app.models.credits import CreditTransaction
from app.modules.credits.service import CreditService
from app.modules.runs.service import RunService
from tests.integration.helpers import make_run, register
from tests.integration.runs_helpers import balance, post_brief

pytestmark = pytest.mark.integration


async def interrupted_run(app: FastAPI, client: httpx.AsyncClient) -> uuid.UUID:
    """A run left `running` and debited, as a crash would leave it."""
    uid = uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])
    run_id = await make_run(app, uid, status="running")
    async with app.state.sessionmaker() as session:
        await CreditService(session).debit_for_run(uid, run_id, 1)
        await session.commit()
    return run_id


async def state(app: FastAPI, run_id: uuid.UUID) -> tuple[AgentRun, list[Message], list[str]]:
    async with app.state.sessionmaker() as session:
        run = (await session.execute(select(AgentRun).where(AgentRun.id == run_id))).scalar_one()
        messages = list(
            (await session.execute(select(Message).where(Message.run_id == run_id))).scalars()
        )
        ledger = list(
            (
                await session.execute(
                    select(CreditTransaction.type).where(CreditTransaction.run_id == run_id)
                )
            ).scalars()
        )
        return run, messages, sorted(ledger)


async def test_startup_fails_and_refunds_interrupted_runs(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    run_id = await interrupted_run(app, client)
    assert await balance(client) == 9

    async with app.router.lifespan_context(app):  # backend start
        pass

    run, messages, ledger = await state(app, run_id)
    assert run.status == "failed"
    assert run.error_code == "run_interrupted"
    assert run.ended_at is not None
    assert ledger == ["run_debit", "run_refund"]
    (message,) = messages
    assert message.role == "assistant"
    assert message.parts[0]["type"] == "text"
    assert "run_interrupted" in message.parts[0]["text"]
    assert "refunded" in message.parts[0]["text"]
    assert await balance(client) == 10


async def test_recovery_is_idempotent(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    run_id = await interrupted_run(app, client)
    async with app.state.sessionmaker() as session:
        service = RunService(session, app.state.agent_registry)
        assert await service.recover_interrupted() == 1
        assert await service.recover_interrupted() == 0
    async with app.router.lifespan_context(app):  # a second startup finds nothing to do
        pass
    _, messages, ledger = await state(app, run_id)
    assert len(messages) == 1
    assert ledger == ["run_debit", "run_refund"]
    assert await balance(client) == 10


async def test_user_can_start_a_new_run_after_recovery(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    await interrupted_run(app, client)
    conv = (
        await client.post("/api/v1/conversations", json={"agent_id": "prospect-generator"})
    ).json()
    assert (
        await post_brief(client, conv["id"])
    ).status_code == 409  # still blocked before recovery
    async with app.router.lifespan_context(app):
        pass
    assert (await post_brief(client, conv["id"])).status_code == 200


async def test_succeeded_and_failed_runs_are_left_alone(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])
    done = await make_run(app, uid, status="succeeded")
    failed = await make_run(app, uid, status="failed")
    async with app.state.sessionmaker() as session:
        assert await RunService(session, app.state.agent_registry).recover_interrupted() == 0
    for run_id, status in ((done, "succeeded"), (failed, "failed")):
        run, messages, _ = await state(app, run_id)
        assert (run.status, messages) == (status, [])
