import asyncio

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.credits import CreditTransaction
from app.modules.credits.service import CreditService
from tests.integration.helpers import make_user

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
