"""Integration fixtures. PostgreSQL comes from POSTGRES_* in the process environment (never .env).

The schema must already be migrated (`alembic upgrade head`)."""

import hashlib
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI
from pydantic_ai import models
from sqlalchemy import delete

from app.core.settings import Settings
from app.main import create_app
from app.models.user import User

ORIGIN = "http://localhost:3000"
PASSWORD = "correct-horse-battery"
PROFILES = Path(__file__).resolve().parents[2] / "profiles"
COMMITTED_PROFILES = ("TEMPLATE.yaml", "example.synthetic.yaml", "tommaso-terrin.public.yaml")


def committed_profile_digests() -> dict[str, str]:
    """SHA-256 of the three committed profile files: no test may ever change them."""
    return {
        name: hashlib.sha256((PROFILES / name).read_bytes()).hexdigest()
        for name in COMMITTED_PROFILES
    }


@pytest.fixture(scope="session", autouse=True)
def committed_profiles_before() -> Iterator[dict[str, str]]:  # pyright: ignore[reportUnusedFunction]
    before = committed_profile_digests()
    yield before
    after = committed_profile_digests()
    assert after == before, "a committed profile file changed during the integration suite"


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
    await application.state.run_executor.shutdown()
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


@pytest.fixture(autouse=True)
def _block_real_model_requests() -> Iterator[None]:  # pyright: ignore[reportUnusedFunction]
    previous = models.ALLOW_MODEL_REQUESTS
    models.ALLOW_MODEL_REQUESTS = False
    yield
    models.ALLOW_MODEL_REQUESTS = previous
