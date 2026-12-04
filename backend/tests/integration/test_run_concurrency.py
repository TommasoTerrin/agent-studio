import asyncio
import json
import uuid

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.credits import CreditTransaction
from tests.integration.helpers import make_run, register
from tests.integration.model_helpers import gated_success_model, use_model
from tests.integration.runs_helpers import (
    balance,
    messages_of,
    new_conversation,
    post_brief,
    runs_of,
)
from tests.integration.stream_helpers import open_stream

pytestmark = pytest.mark.integration


async def user_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


async def debit_count(app: FastAPI, uid: uuid.UUID) -> int:
    async with app.state.sessionmaker() as session:
        return (
            await session.execute(
                select(func.count())
                .select_from(CreditTransaction)
                .where(CreditTransaction.user_id == uid, CreditTransaction.type == "run_debit")
            )
        ).scalar_one()


async def test_database_allows_one_active_run_per_user(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    await make_run(app, uid, status="running")
    with pytest.raises(IntegrityError, match="ux_agent_runs_active_user"):
        await make_run(app, uid, status="pending")
    await make_run(app, uid, status="failed")  # finished runs are unlimited


async def test_second_submission_while_active_is_409(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    await make_run(app, uid, status="running")
    conv = await new_conversation(client)
    r = await post_brief(client, conv)
    assert r.status_code == 409
    assert r.json()["code"] == "run_in_progress"
    assert await balance(client) == 10
    assert await runs_of(app, conv) == []
    assert await messages_of(app, conv) == []


@pytest.mark.parametrize("same_conversation", [True, False])
async def test_concurrent_double_submit_creates_and_debits_exactly_one_run(
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    same_conversation: bool,
) -> None:
    gate = asyncio.Event()
    use_model(monkeypatch, gated_success_model(gate))  # the winning run stays active
    await register(client)
    uid = await user_id(client)
    first = await new_conversation(client)
    second = first if same_conversation else await new_conversation(client)
    streams = await asyncio.gather(
        open_stream(app, client, first), open_stream(app, client, second)
    )
    assert sorted(s.status for s in streams) == [200, 409]
    loser = next(s for s in streams if s.status == 409)
    assert json.loads(await loser.read_text())["code"] == "run_in_progress"
    gate.set()
    await next(s for s in streams if s.status == 200).read_all()
    await app.state.run_executor.wait_idle()
    all_runs = [*await runs_of(app, first)]
    if not same_conversation:
        all_runs += await runs_of(app, second)
    assert len(all_runs) == 1
    assert await debit_count(app, uid) == 1
    assert await balance(client) == 9
