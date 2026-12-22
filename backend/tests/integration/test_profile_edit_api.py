"""Integration tests for `GET /api/v1/profile/edit` (4.2): editor state and permissions."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete

from app.core.settings import Settings
from app.main import create_app
from app.models.user import User
from app.profile.store import file_version
from app.profile.yaml_io import dump_yaml, load_yaml_text, to_plain
from tests.integration.conftest import new_client
from tests.integration.helpers import register, set_role

pytestmark = pytest.mark.integration

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
SYNTHETIC = PROFILES / "example.synthetic.yaml"
PUBLIC = PROFILES / "tommaso-terrin.public.yaml"
EDIT = "/api/v1/profile/edit"


@asynccontextmanager
async def _client(application: FastAPI) -> AsyncGenerator[httpx.AsyncClient]:
    async with new_client(application) as client:
        try:
            yield client
        finally:
            await application.state.run_executor.shutdown()
            async with application.state.engine.begin() as conn:
                await conn.execute(delete(User))
            await application.state.engine.dispose()


def _private_data() -> dict[str, Any]:
    data = cast("dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8"))))
    data["metadata"] = {"synthetic": False, "public": False, "version": 2}
    data["identity"]["name"] = "Private Person"
    return data


def _public_data() -> dict[str, Any]:
    data = cast("dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8"))))
    data["metadata"] = {"public": True, "version": 2}
    for field in ("phone", "email", "location"):
        data["identity"]["contacts"].pop(field)
    data["identity"]["name"] = "Public Person"
    return data


def _write(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump_yaml(data).encode("utf-8"))
    return path


def _private_path(tmp_path: Path) -> Path:
    return _write(tmp_path / "profiles" / "private" / "candidate.private.yaml", _private_data())


def _app(settings: Settings, path: Path) -> FastAPI:
    return create_app(settings.model_copy(update={"candidate_profile_path": str(path)}))


async def _admin(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "root@example.com")
    await set_role(app, "root@example.com", "admin")


async def test_anonymous_401(db_settings: Settings, tmp_path: Path) -> None:
    app = _app(db_settings, _private_path(tmp_path))
    async with _client(app) as client:
        response = await client.get(EDIT)
        assert response.status_code == 401
        assert response.json()["code"] == "not_authenticated"


async def test_non_admin_private_profile_404(db_settings: Settings, tmp_path: Path) -> None:
    app = _app(db_settings, _private_path(tmp_path))
    async with _client(app) as client:
        await register(client, "user@example.com")
        response = await client.get(EDIT)
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"
        assert "Private Person" not in response.text


async def test_non_admin_public_profile_403(db_settings: Settings, tmp_path: Path) -> None:
    path = _write(tmp_path / "public.yaml", _public_data())
    app = _app(db_settings, path)
    async with _client(app) as client:
        await register(client, "user@example.com")
        response = await client.get(EDIT)
        assert response.status_code == 403
        assert response.json()["code"] == "forbidden"
        assert "Public Person" not in response.text


async def test_admin_public_profile_is_read_only_with_reason(
    db_settings: Settings,
) -> None:
    before = PUBLIC.read_bytes()
    app = _app(db_settings, PUBLIC)
    async with _client(app) as client:
        await _admin(app, client)
        response = await client.get(EDIT)
        assert response.status_code == 200
        body = response.json()
        assert body["editable"] is False
        assert body["reason"] == "public"
        assert body["version"] == file_version(before)
        assert body["history"] == []
        assert body["profile"]["summary"]
    assert PUBLIC.read_bytes() == before


async def test_admin_private_copy_is_editable(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    data = _private_data()
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        response = await client.get(EDIT)
        assert response.status_code == 200
        body = response.json()
        assert body["editable"] is True
        assert body["reason"] is None
        assert body["version"] == file_version(path.read_bytes())
        assert body["profile"]["summary"] == data["summary"]
        assert body["profile"]["identity"] == {"headline": data["identity"]["headline"]}
        assert body["limits"]["experience"] == 12
        assert body["limits"]["projects"] == 16
        assert body["limits"]["details"] == 10
        assert body["history"] == []
        assert response.headers["content-type"].startswith("application/json")


async def test_outside_private_is_read_only(db_settings: Settings, tmp_path: Path) -> None:
    path = _write(tmp_path / "me.private.yaml", _private_data())
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        body = (await client.get(EDIT)).json()
        assert body["editable"] is False
        assert body["reason"] == "outside_private"


async def test_invalid_yaml_error_has_no_profile_text(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        broken = (
            path.read_bytes()
            .decode("utf-8")
            .replace("name: Private Person", "name: [Private Person")
        )
        path.write_bytes(broken.encode("utf-8"))

        response = await client.get(EDIT)

        assert response.status_code == 409
        body = response.json()
        assert body["code"] == "profile_unreadable"
        assert "line" in body["detail"]
        assert "column" in body["detail"]
        assert "Private Person" not in response.text
        assert str(path) not in response.text
        assert path.read_bytes() == broken.encode("utf-8")
