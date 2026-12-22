import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete

from app.core.settings import Settings
from app.main import create_app
from app.models.user import User
from app.profile.yaml_io import load_yaml_text, to_plain
from tests.integration.conftest import ORIGIN
from tests.integration.helpers import register, set_role

pytestmark = pytest.mark.integration

SYNTHETIC = Path(__file__).resolve().parents[2] / "profiles" / "example.synthetic.yaml"


async def _balance(client: httpx.AsyncClient) -> int:
    return (await client.get("/api/v1/auth/me")).json()["credits"]


def _profile_app(
    db_settings: Settings, tmp_path: Path, data: dict[str, Any], filename: str
) -> FastAPI:
    path = tmp_path / filename
    path.write_text(json.dumps(data), encoding="utf-8")
    return create_app(db_settings.model_copy(update={"candidate_profile_path": str(path)}))


async def _teardown(application: FastAPI) -> None:
    await application.state.run_executor.shutdown()
    async with application.state.engine.begin() as conn:
        await conn.execute(delete(User))
    await application.state.engine.dispose()


async def test_admin_gets_cv_with_csp_headers(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "root@example.com")
    await set_role(app, "root@example.com", "admin")
    response = await client.get("/api/v1/cv")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    csp = response.headers["content-security-policy"]
    assert "script-src 'none'" in csp
    assert "frame-ancestors 'self'" in csp
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "private, no-store"
    assert "<html lang=" in response.text


async def test_cv_costs_no_credits(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "root@example.com")
    await set_role(app, "root@example.com", "admin")
    before = await _balance(client)
    assert (await client.get("/api/v1/cv")).status_code == 200
    assert await _balance(client) == before


async def test_anonymous_gets_401(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/v1/cv")).status_code == 401


async def test_regular_user_gets_cv_for_synthetic_profile(client: httpx.AsyncClient) -> None:
    await register(client, "user@example.com")
    response = await client.get("/api/v1/cv")
    assert response.status_code == 200
    assert "Alex Example (synthetic)" in response.text


@pytest.fixture
async def real_profile_app(db_settings: Settings, tmp_path: Path) -> AsyncIterator[FastAPI]:
    data: dict[str, Any] = cast(
        "dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8")))
    )
    data["metadata"]["synthetic"] = False
    data["identity"]["name"] = "Real Person"
    application = _profile_app(db_settings, tmp_path, data, "real.private.yaml")
    yield application
    await _teardown(application)


async def test_regular_user_gets_404_for_real_profile(real_profile_app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=real_profile_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"Origin": ORIGIN}
    ) as client:
        await register(client, "user@example.com")
        response = await client.get("/api/v1/cv")
        assert response.status_code == 404
        assert "Real Person" not in response.text
        assert "example.com" not in response.text.replace("user@example.com", "")

        await register(client, "root@example.com")
        await set_role(real_profile_app, "root@example.com", "admin")
        admin = await client.get("/api/v1/cv")
        assert admin.status_code == 200
        assert "Real Person" in admin.text


@pytest.fixture
async def public_profile_app(db_settings: Settings, tmp_path: Path) -> AsyncIterator[FastAPI]:
    data: dict[str, Any] = cast(
        "dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8")))
    )
    data["metadata"] = {"public": True, "version": 2}
    for field in ("phone", "email", "location"):
        data["identity"]["contacts"].pop(field)
    data["identity"]["name"] = "Public Person"
    application = _profile_app(db_settings, tmp_path, data, "public.yaml")
    yield application
    await _teardown(application)


async def test_regular_user_gets_cv_for_public_profile(public_profile_app: FastAPI) -> None:
    transport = httpx.ASGITransport(app=public_profile_app)
    async with httpx.AsyncClient(
        transport=transport, base_url="http://test", headers={"Origin": ORIGIN}
    ) as client:
        await register(client, "user@example.com")
        response = await client.get("/api/v1/cv")
        assert response.status_code == 200
        assert "Public Person" in response.text
        assert "tel:" not in response.text
        assert "mailto:" not in response.text
