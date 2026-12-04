import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.credits import CreditTransaction
from tests.integration.conftest import new_client
from tests.integration.helpers import register, set_role

pytestmark = pytest.mark.integration

URL = "/api/v1/admin/credit-grants"


def body(email: str = "bob@example.com", **over: object) -> dict[str, object]:
    return {"email": email, "amount": 5, "reason": "Welcome", "idempotency_key": "k1"} | over


async def _admin(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "root@example.com")
    await set_role(app, "root@example.com", "admin")


async def _balance(client: httpx.AsyncClient) -> int:
    return (await client.get("/api/v1/auth/me")).json()["credits"]


async def test_admin_grants_credits(app: FastAPI, client: httpx.AsyncClient) -> None:
    await _admin(app, client)
    async with new_client(app) as bob:
        await register(bob, "bob@example.com")
        r = await client.post(URL, json=body())
        assert r.status_code == 201
        assert r.json()["amount"] == 5
        assert r.json()["balance_after"] == 15
        assert await _balance(bob) == 15
    async with app.state.sessionmaker() as session:
        entry = (
            await session.execute(
                select(CreditTransaction).where(CreditTransaction.type == "admin_grant")
            )
        ).scalar_one()
        assert entry.reason == "Welcome"
        assert entry.actor_id is not None


async def test_replayed_grant_returns_original(app: FastAPI, client: httpx.AsyncClient) -> None:
    await _admin(app, client)
    async with new_client(app) as bob:
        await register(bob, "bob@example.com")
        first = await client.post(URL, json=body())
        again = await client.post(URL, json=body())
        assert again.status_code == 200
        assert again.json()["id"] == first.json()["id"]
        assert await _balance(bob) == 15


async def test_unknown_user_is_404_and_writes_nothing(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await _admin(app, client)
    r = await client.post(URL, json=body("nobody@example.com"))
    assert r.status_code == 404
    async with app.state.sessionmaker() as session:
        rows = (
            (
                await session.execute(
                    select(CreditTransaction).where(CreditTransaction.type == "admin_grant")
                )
            )
            .scalars()
            .all()
        )
        assert rows == []


async def test_non_admin_is_forbidden_and_anonymous_unauthorized(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    async with new_client(app) as anon:
        assert (await anon.post(URL, json=body())).status_code == 401
    await register(client, "bob@example.com")
    r = await client.post(URL, json=body())
    assert r.status_code == 403
    assert await _balance(client) == 10


@pytest.mark.parametrize("amount", [0, -3, 10001])
async def test_amount_bounds(app: FastAPI, client: httpx.AsyncClient, amount: int) -> None:
    await _admin(app, client)
    r = await client.post(URL, json=body("root@example.com", amount=amount))
    assert r.status_code == 422
