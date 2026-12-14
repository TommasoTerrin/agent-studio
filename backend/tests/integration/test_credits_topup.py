import asyncio

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.credits import CreditTransaction
from app.modules.credits.service import CreditService
from tests.integration.conftest import new_client
from tests.integration.helpers import make_user, register

pytestmark = pytest.mark.integration


async def test_top_up_increases_balance_and_writes_entry(app: FastAPI) -> None:
    user_id = await make_user(app, "top@example.com", balance=10)
    async with app.state.sessionmaker() as session:
        entry, created = await CreditService(session).top_up(user_id, 10, "k1")
        await session.commit()
    assert created is True
    assert entry.type == "self_topup"
    assert entry.amount == 10
    assert entry.balance_after == 20
    assert entry.reason == "Self-service top-up"
    assert entry.idempotency_key == f"topup:{user_id}:k1"
    async with app.state.sessionmaker() as session:
        service = CreditService(session)
        assert await service.balance(user_id) == 20
        assert await service.ledger_sum(user_id) == 20


async def test_replayed_key_returns_original_without_crediting(app: FastAPI) -> None:
    user_id = await make_user(app, "replay@example.com", balance=10)
    async with app.state.sessionmaker() as session:
        first, created = await CreditService(session).top_up(user_id, 5, "same")
        await session.commit()
    async with app.state.sessionmaker() as session:
        again, created_again = await CreditService(session).top_up(user_id, 5, "same")
        await session.commit()
    assert created is True
    assert created_again is False
    assert again.id == first.id
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).balance(user_id) == 15


async def test_same_key_for_two_users_credits_both(app: FastAPI) -> None:
    first_user = await make_user(app, "a@example.com", balance=0)
    second_user = await make_user(app, "b@example.com", balance=0)
    async with app.state.sessionmaker() as session:
        service = CreditService(session)
        one, created_one = await service.top_up(first_user, 10, "shared")
        two, created_two = await service.top_up(second_user, 10, "shared")
        await session.commit()
    assert created_one is True
    assert created_two is True
    assert one.id != two.id
    async with app.state.sessionmaker() as session:
        service = CreditService(session)
        assert await service.balance(first_user) == 10
        assert await service.balance(second_user) == 10


async def test_concurrent_same_key_credits_once(app: FastAPI) -> None:
    user_id = await make_user(app, "race@example.com", balance=0)

    async def attempt() -> None:
        async with app.state.sessionmaker() as session:
            await CreditService(session).top_up(user_id, 10, "race")
            await session.commit()

    await asyncio.gather(*(attempt() for _ in range(10)))

    async with app.state.sessionmaker() as session:
        assert await CreditService(session).balance(user_id) == 10
        entries = (
            (
                await session.execute(
                    select(CreditTransaction).where(CreditTransaction.type == "self_topup")
                )
            )
            .scalars()
            .all()
        )
        assert len(entries) == 1
        assert await CreditService(session).ledger_sum(user_id) == 10


async def test_ledger_reconciles_after_top_ups(app: FastAPI) -> None:
    user_id = await make_user(app, "sum@example.com", balance=1)
    for amount in (3, 7, 2):
        async with app.state.sessionmaker() as session:
            await CreditService(session).top_up(user_id, amount, f"k{amount}")
            await session.commit()
    async with app.state.sessionmaker() as session:
        service = CreditService(session)
        assert await service.balance(user_id) == 13
        assert await service.ledger_sum(user_id) == 13


URL = "/api/v1/credits/top-ups"


def top_up_body(amount: int = 10, key: str = "k1") -> dict[str, object]:
    return {"amount": amount, "idempotency_key": key}


async def test_post_top_up_201_then_replay_200(client: httpx.AsyncClient) -> None:
    await register(client)
    first = await client.post(URL, json=top_up_body())
    assert first.status_code == 201
    data = first.json()
    assert set(data) == {"id", "amount", "balance_after", "created_at"}
    assert data["amount"] == 10
    assert data["balance_after"] == 20
    replay = await client.post(URL, json=top_up_body())
    assert replay.status_code == 200
    assert replay.json()["id"] == data["id"]
    credits = (await client.get("/api/v1/credits")).json()
    assert credits["balance"] == 20
    assert credits["total"] == 2


async def test_amount_above_max_is_422_and_nothing_written(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.post(URL, json=top_up_body(amount=11))
    assert r.status_code == 422
    assert r.json()["code"] == "invalid_topup_amount"
    assert "10" in r.json()["detail"]
    credits = (await client.get("/api/v1/credits")).json()
    assert credits["balance"] == 10
    assert credits["total"] == 1


async def test_amount_zero_is_422(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.post(URL, json=top_up_body(amount=0))
    assert r.status_code == 422
    assert r.json()["code"] == "validation_error"


async def test_anonymous_top_up_is_401(app: FastAPI) -> None:
    async with new_client(app) as anon:
        assert (await anon.post(URL, json=top_up_body())).status_code == 401


async def test_cross_origin_top_up_is_403(client: httpx.AsyncClient) -> None:
    await register(client)
    r = await client.post(URL, json=top_up_body(), headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


async def test_get_credits_includes_topup_max(client: httpx.AsyncClient) -> None:
    await register(client)
    data = (await client.get("/api/v1/credits")).json()
    assert data["topup_max"] == 10
