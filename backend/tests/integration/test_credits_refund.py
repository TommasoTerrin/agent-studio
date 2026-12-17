import asyncio
import uuid

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.credits import CreditTransaction
from app.modules.credits.service import CreditService
from tests.integration.helpers import make_run, make_user

pytestmark = pytest.mark.integration


async def _debit(app: FastAPI, uid: uuid.UUID, run_id: uuid.UUID) -> None:
    async with app.state.sessionmaker() as session:
        await CreditService(session).debit_for_run(uid, run_id, 1)
        await session.commit()


async def _refund(app: FastAPI, run_id: uuid.UUID) -> bool:
    async with app.state.sessionmaker() as session:
        refunded = await CreditService(session).refund_run(run_id)
        await session.commit()
        return refunded


async def _refund_entries(app: FastAPI, run_id: uuid.UUID) -> list[CreditTransaction]:
    async with app.state.sessionmaker() as session:
        result = await session.execute(
            select(CreditTransaction).where(
                CreditTransaction.run_id == run_id, CreditTransaction.type == "run_refund"
            )
        )
        return list(result.scalars().all())


async def test_refund_credits_back_the_debited_amount(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = await make_run(app, uid)
    await _debit(app, uid, run_id)
    assert await _refund(app, run_id) is True
    (entry,) = await _refund_entries(app, run_id)
    assert (entry.amount, entry.balance_after, entry.user_id) == (1, 3, uid)
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 3
        assert await svc.ledger_sum(uid) == 3


async def test_duplicate_refund_has_no_effect(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = await make_run(app, uid)
    await _debit(app, uid, run_id)
    assert await _refund(app, run_id) is True
    assert await _refund(app, run_id) is False
    assert len(await _refund_entries(app, run_id)) == 1
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).balance(uid) == 3


async def test_concurrent_refunds_credit_once(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = await make_run(app, uid)
    await _debit(app, uid, run_id)
    results = await asyncio.gather(*(_refund(app, run_id) for _ in range(5)))
    assert results.count(True) == 1
    assert len(await _refund_entries(app, run_id)) == 1
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).balance(uid) == 3


async def test_refund_without_debit_writes_nothing(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = uuid.uuid4()
    assert await _refund(app, run_id) is False
    assert await _refund_entries(app, run_id) == []
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 3
        assert await svc.ledger_sum(uid) == 3


async def test_refund_after_zero_cost_debit_writes_nothing(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = await make_run(app, uid)
    async with app.state.sessionmaker() as session:
        await CreditService(session).debit_for_run(uid, run_id, 0)
        await session.commit()
    assert await _refund(app, run_id) is False
    assert await _refund_entries(app, run_id) == []
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 3
        assert await svc.ledger_sum(uid) == 3
