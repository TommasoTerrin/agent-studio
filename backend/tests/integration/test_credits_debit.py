import uuid

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.credits import CreditTransaction
from app.modules.credits.service import CreditService, InsufficientCredits
from tests.integration.helpers import make_run, make_user

pytestmark = pytest.mark.integration


async def test_debit_with_sufficient_balance(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = await make_run(app, uid)
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).debit_for_run(uid, run_id, 1) == 2
        await session.commit()
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 2
        entry = (
            await session.execute(
                select(CreditTransaction).where(CreditTransaction.run_id == run_id)
            )
        ).scalar_one()
        assert (entry.type, entry.amount, entry.balance_after) == ("run_debit", -1, 2)


async def test_zero_cost_debit_writes_nothing_with_zero_balance(app: FastAPI) -> None:
    uid = await make_user(app, balance=0)
    run_id = await make_run(app, uid)
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).debit_for_run(uid, run_id, 0) == 0
        await session.commit()
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 0
        rows = (
            (
                await session.execute(
                    select(CreditTransaction).where(CreditTransaction.run_id == run_id)
                )
            )
            .scalars()
            .all()
        )
        assert rows == []
        assert await svc.ledger_sum(uid) == 0


async def test_negative_cost_rejected(app: FastAPI) -> None:
    uid = await make_user(app, balance=3)
    run_id = uuid.uuid4()
    async with app.state.sessionmaker() as session:
        with pytest.raises(ValueError):
            await CreditService(session).debit_for_run(uid, run_id, -1)
        await session.rollback()
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).balance(uid) == 3


async def test_insufficient_balance_writes_nothing(app: FastAPI) -> None:
    uid = await make_user(app, balance=0)
    run_id = uuid.uuid4()
    async with app.state.sessionmaker() as session:
        with pytest.raises(InsufficientCredits) as exc:
            await CreditService(session).debit_for_run(uid, run_id, 1)
        assert exc.value.code == "insufficient_credits"
        assert exc.value.status == 402
        await session.rollback()
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 0
        rows = (
            (
                await session.execute(
                    select(CreditTransaction).where(CreditTransaction.run_id == run_id)
                )
            )
            .scalars()
            .all()
        )
        assert rows == []
        assert await svc.ledger_sum(uid) == 0
