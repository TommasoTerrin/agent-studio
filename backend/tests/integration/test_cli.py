import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.cli import CliError, create_admin, promote
from app.core.settings import Settings
from app.models.user import User
from app.modules.credits.service import CreditService
from tests.integration.helpers import register

pytestmark = pytest.mark.integration


async def role_of(app: FastAPI, email: str) -> str:
    async with app.state.sessionmaker() as session:
        return (await session.execute(select(User.role).where(User.email == email))).scalar_one()


async def test_promote_makes_user_admin(
    app: FastAPI, client: httpx.AsyncClient, db_settings: Settings
) -> None:
    await register(client, "ada@example.com")
    assert await role_of(app, "ada@example.com") == "user"
    await promote(db_settings, "ADA@example.com")
    assert await role_of(app, "ada@example.com") == "admin"


async def test_promote_unknown_email_fails(app: FastAPI, db_settings: Settings) -> None:
    with pytest.raises(CliError):
        await promote(db_settings, "ghost@example.com")


async def test_create_admin(app: FastAPI, db_settings: Settings) -> None:
    await create_admin(db_settings, "Root@Example.com", "a-long-enough-password")
    assert await role_of(app, "root@example.com") == "admin"
    async with app.state.sessionmaker() as session:  # every user has exactly one wallet
        uid = (
            await session.execute(select(User.id).where(User.email == "root@example.com"))
        ).scalar_one()
        svc = CreditService(session)
        assert await svc.balance(uid) == db_settings.credits_initial_grant
        assert await svc.ledger_sum(uid) == db_settings.credits_initial_grant
    with pytest.raises(CliError):
        await create_admin(db_settings, "root@example.com", "a-long-enough-password")
    with pytest.raises(CliError):
        await create_admin(db_settings, "short@example.com", "short")
