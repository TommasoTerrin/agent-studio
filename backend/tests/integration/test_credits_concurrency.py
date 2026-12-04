import asyncio
import uuid

import pytest
from fastapi import FastAPI

from app.modules.credits.service import CreditService, InsufficientCredits
from tests.integration.helpers import make_user

pytestmark = pytest.mark.integration


async def try_debit(app: FastAPI, uid: uuid.UUID) -> bool:
    async with app.state.sessionmaker() as session:
        try:
            await CreditService(session).debit_for_run(uid, uuid.uuid4(), 1)
            await session.commit()
        except InsufficientCredits:
            await session.rollback()
            return False
    return True


async def test_parallel_debits_on_last_credit(app: FastAPI) -> None:
    uid = await make_user(app, balance=1)
    results = await asyncio.gather(*(try_debit(app, uid) for _ in range(10)))
    assert results.count(True) == 1
    assert results.count(False) == 9
    async with app.state.sessionmaker() as session:
        svc = CreditService(session)
        assert await svc.balance(uid) == 0
        assert await svc.ledger_sum(uid) == 0
