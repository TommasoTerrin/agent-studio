"""Needs PostgreSQL; connection comes from POSTGRES_* in the process environment (never .env)."""

import httpx
import pytest
from fastapi import FastAPI

from app.core.settings import Settings
from app.main import create_app

pytestmark = pytest.mark.integration


@pytest.fixture
def db_settings() -> Settings:
    # Reads POSTGRES_*/JWT_SECRET_KEY from the process environment (CI or local shell).
    return Settings(_env_file=None, environment="test", agent_model="test")  # pyright: ignore[reportCallIssue]


async def call(app: FastAPI, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(url)


async def test_ready_ok_when_database_up(db_settings: Settings) -> None:
    app = create_app(db_settings)
    r = await call(app, "/api/v1/health/ready")
    await app.state.engine.dispose()
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


async def test_ready_503_when_database_unreachable(db_settings: Settings) -> None:
    broken = db_settings.model_copy(update={"postgres_port": 1})
    app = create_app(broken)
    r = await call(app, "/api/v1/health/ready")
    await app.state.engine.dispose()
    assert r.status_code == 503
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["checks"] == {"database": "failing"}


async def test_live_ok_without_database(db_settings: Settings) -> None:
    broken = db_settings.model_copy(update={"postgres_port": 1})
    r = await call(create_app(broken), "/api/v1/health/live")
    assert r.status_code == 200
