"""Integration fixtures. PostgreSQL comes from POSTGRES_* in the process environment (never .env).

The schema must already be migrated (`alembic upgrade head`)."""

from collections.abc import AsyncIterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete

from app.core.settings import Settings
from app.main import create_app
from app.models.user import User

ORIGIN = "http://localhost:3000"
PASSWORD = "correct-horse-battery"


@pytest.fixture
def db_settings(tmp_path: Path) -> Settings:
    return Settings(  # pyright: ignore[reportCallIssue]
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="test",
        agent_model="test",
        artifact_storage_dir=str(tmp_path / "artifacts"),
    )


@pytest.fixture
async def app(db_settings: Settings) -> AsyncIterator[FastAPI]:
    application = create_app(db_settings)
    yield application
    async with application.state.engine.begin() as conn:
        await conn.execute(delete(User))  # wallets/transactions cascade
    await application.state.engine.dispose()


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[httpx.AsyncClient]:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"Origin": ORIGIN}
    ) as c:
        yield c


def new_client(app: FastAPI) -> httpx.AsyncClient:
    """A second, cookie-isolated client (another browser)."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://test",
        headers={"Origin": ORIGIN},
    )
