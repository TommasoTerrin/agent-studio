"""Shared helpers for integration tests."""

import uuid

import httpx
from fastapi import FastAPI
from sqlalchemy import update

from app.models.chat import AgentRun, Conversation
from app.models.credits import CreditWallet
from app.models.user import User
from app.modules.credits.service import CreditService
from tests.integration.conftest import PASSWORD


async def register(client: httpx.AsyncClient, email: str = "ada@example.com") -> httpx.Response:
    return await client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})


async def set_role(app: FastAPI, email: str, role: str) -> None:
    async with app.state.engine.begin() as conn:
        await conn.execute(update(User).where(User.email == email).values(role=role))


async def assert_owned_resource_is_404(
    owner: httpx.AsyncClient, other: httpx.AsyncClient, url: str
) -> None:
    """Ownership rule: the owner sees the resource, anyone else gets an indistinguishable 404."""
    assert (await owner.get(url)).status_code == 200
    foreign = await other.get(url)
    missing = await other.get(url.rsplit("/", 1)[0] + "/00000000-0000-0000-0000-000000000000")
    assert foreign.status_code == 404
    assert foreign.json()["code"] == missing.json()["code"] == "not_found"


async def make_user(
    app: FastAPI, email: str = "svc@example.com", balance: int = 10, role: str = "user"
) -> uuid.UUID:
    """Insert a user with a wallet directly (no Argon2 cost) for service-level tests."""
    async with app.state.sessionmaker() as session:
        user = User(email=email, password_hash="not-a-real-hash", role=role)
        session.add(user)
        await session.flush()
        await CreditService(session).open_wallet(user.id, balance)
        await session.commit()
        return user.id


async def make_run(
    app: FastAPI, user_id: uuid.UUID, status: str = "succeeded", agent_id: str = "job-screening"
) -> uuid.UUID:
    """Insert a conversation and a run (not active by default) so ledger rows can reference it."""
    async with app.state.sessionmaker() as session:
        conversation = Conversation(user_id=user_id, agent_id=agent_id, title="t")
        session.add(conversation)
        await session.flush()
        run = AgentRun(
            user_id=user_id,
            conversation_id=conversation.id,
            agent_id=agent_id,
            status=status,
            input={},
        )
        session.add(run)
        await session.commit()
        return run.id


async def set_balance(app: FastAPI, user_id: uuid.UUID, balance: int) -> None:
    """Force a wallet balance (tests only; leaves the ledger untouched)."""
    async with app.state.engine.begin() as conn:
        await conn.execute(
            update(CreditWallet).where(CreditWallet.user_id == user_id).values(balance=balance)
        )
