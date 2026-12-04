import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.credits import CreditTransaction
from tests.integration.helpers import register

pytestmark = pytest.mark.integration


async def test_new_user_balance_and_signup_grant(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    me = (await client.get("/api/v1/auth/me")).json()
    assert me["credits"] == 10
    async with app.state.sessionmaker() as session:
        rows = (await session.execute(select(CreditTransaction))).scalars().all()
    assert len(rows) == 1
    assert (rows[0].type, rows[0].amount, rows[0].balance_after) == ("signup_grant", 10, 10)
    assert rows[0].idempotency_key == f"signup:{me['id']}"


async def test_failed_registration_leaves_no_wallet(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    await register(client, "ADA@example.com")  # 409
    async with app.state.sessionmaker() as session:
        rows = (await session.execute(select(CreditTransaction))).scalars().all()
    assert len(rows) == 1
