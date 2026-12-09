import random
import uuid

import httpx
import pytest
from fastapi import FastAPI

from app.modules.credits.service import CreditService, InsufficientCredits
from tests.integration.conftest import new_client
from tests.integration.helpers import make_run, make_user, register

pytestmark = pytest.mark.integration


async def test_history_lists_newest_first(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    me = (await client.get("/api/v1/auth/me")).json()
    async with app.state.sessionmaker() as session:
        uid = uuid.UUID(me["id"])
        await CreditService(session).debit_for_run(uid, await make_run(app, uid), 1)
        await session.commit()
    r = await client.get("/api/v1/credits")
    assert r.status_code == 200
    data = r.json()
    assert data["balance"] == 9
    assert [e["type"] for e in data["entries"]] == ["run_debit", "signup_grant"]
    assert [e["amount"] for e in data["entries"]] == [-1, 10]
    assert data["total"] == 2


async def test_pagination(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])
    for _ in range(4):
        async with app.state.sessionmaker() as session:
            await CreditService(session).debit_for_run(uid, await make_run(app, uid), 1)
            await session.commit()
    first = (await client.get("/api/v1/credits", params={"page_size": 2})).json()
    second = (await client.get("/api/v1/credits", params={"page_size": 2, "page": 2})).json()
    third = (await client.get("/api/v1/credits", params={"page_size": 2, "page": 3})).json()
    assert [len(p["entries"]) for p in (first, second, third)] == [2, 2, 1]
    ids = [e["id"] for p in (first, second, third) for e in p["entries"]]
    assert len(set(ids)) == 5
    assert first["total"] == 5
    assert third["entries"][-1]["type"] == "signup_grant"


@pytest.mark.parametrize("params", [{"page_size": 101}, {"page_size": 0}, {"page": 0}])
async def test_pagination_bounds(
    app: FastAPI, client: httpx.AsyncClient, params: dict[str, int]
) -> None:
    await register(client)
    assert (await client.get("/api/v1/credits", params=params)).status_code == 422


async def test_requires_authentication(app: FastAPI) -> None:
    async with new_client(app) as anon:
        assert (await anon.get("/api/v1/credits")).status_code == 401


async def test_never_includes_other_users_entries(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "ada@example.com")
    other = await make_user(app, "other@example.com", balance=7)
    async with app.state.sessionmaker() as session:
        await CreditService(session).debit_for_run(other, await make_run(app, other), 1)
        await session.commit()
    data = (await client.get("/api/v1/credits")).json()
    assert data["total"] == 1
    assert [e["amount"] for e in data["entries"]] == [10]


async def test_ledger_reconciles_over_random_operations(app: FastAPI) -> None:
    rng = random.Random(20240607)  # noqa: S311 - deterministic test data
    uid = await make_user(app, "prop@example.com", balance=3)
    debited: list[uuid.UUID] = []
    for i in range(60):
        op = rng.choice(["debit", "debit", "refund", "refund_again", "grant"])
        async with app.state.sessionmaker() as session:
            svc = CreditService(session)
            try:
                if op == "debit":
                    run_id = await make_run(app, uid)
                    await svc.debit_for_run(uid, run_id, rng.randint(1, 3))
                    debited.append(run_id)
                elif op == "grant":
                    await svc.grant_by_email(
                        "prop@example.com", rng.randint(1, 5), "r", f"k{i}", uid
                    )
                elif debited:
                    await svc.refund_run(rng.choice(debited))
                await session.commit()
            except InsufficientCredits:
                await session.rollback()
        async with app.state.sessionmaker() as session:
            svc = CreditService(session)
            balance = await svc.balance(uid)
            assert balance >= 0
            assert balance == await svc.ledger_sum(uid)
