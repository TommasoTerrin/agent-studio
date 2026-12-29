"""Integration tests for history and restore (4.4)."""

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
SAVE = "/api/v1/profile"
HISTORY = "/api/v1/profile/history"
RESTORE = "/api/v1/profile/restore"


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


def _private_path(tmp_path: Path) -> Path:
    path = tmp_path / "profiles" / "private" / "candidate.private.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(dump_yaml(_private_data()).encode("utf-8"))
    return path


def _app(settings: Settings, path: Path) -> FastAPI:
    return create_app(settings.model_copy(update={"candidate_profile_path": str(path)}))


async def _admin(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client, "root@example.com")
    await set_role(app, "root@example.com", "admin")


async def _state(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(EDIT)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


async def _save_summary(client: httpx.AsyncClient, text: str) -> str:
    state = await _state(client)
    draft = state["profile"]
    draft["summary"] = text
    response = await client.put(SAVE, json={"base_version": state["version"], "draft": draft})
    assert response.status_code == 200
    version: str = response.json()["version"]
    return version


async def _history(client: httpx.AsyncClient) -> list[dict[str, Any]]:
    response = await client.get(HISTORY)
    assert response.status_code == 200
    snapshots: list[dict[str, Any]] = response.json()["history"]
    return snapshots


async def test_history_lists_snapshots_newest_first(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    original = file_version(path.read_bytes())
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        assert await _history(client) == []

        first_version = await _save_summary(client, "First saved summary of the candidate.")
        assert first_version != original
        listed = await _history(client)
        assert [item["version"] for item in listed] == [original]
        assert listed[0]["current"] is False
        assert listed[0]["id"].endswith(f"-{original}")

        second_version = await _save_summary(client, "Second saved summary of the candidate.")
        assert second_version != first_version
        listed = await _history(client)
        assert [item["version"] for item in listed] == [first_version, original]
        assert [item["timestamp"] for item in listed] == sorted(
            [item["timestamp"] for item in listed], reverse=True
        )
        assert [item["current"] for item in listed] == [False, False]
        assert (await _state(client))["history"] == listed

        third_version = await _save_summary(client, "Third saved summary of the candidate.")
        listed = await _history(client)
        assert [item["version"] for item in listed] == [second_version, first_version, original]
        # Snapshots hold the bytes a save replaced, so the live version is not among them.
        assert [item["current"] for item in listed] == [False, False, False]
        assert file_version(path.read_bytes()) == third_version


async def test_restore_roundtrip_through_api(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    original_bytes = path.read_bytes()
    original_version = file_version(original_bytes)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        edited = await _save_summary(client, "Edited summary of the candidate.")
        before_restore = path.read_bytes()

        listed = await _history(client)
        snapshot_id = listed[0]["id"]

        restored = await client.post(
            RESTORE, json={"base_version": edited, "snapshot_id": snapshot_id}
        )

        assert restored.status_code == 200
        version = restored.json()["version"]
        assert version != edited
        # The version token is the hash of the content: the restored bytes are the original ones.
        assert version == original_version
        assert path.read_bytes() == original_bytes
        state = await _state(client)
        assert state["version"] == version
        assert state["profile"]["summary"] == _private_data()["summary"]
        listed = await _history(client)
        assert [item["version"] for item in listed] == [edited, original_version]
        # The restored file has the content of the oldest snapshot, which is therefore current.
        assert [item["current"] for item in listed] == [False, True]

        # A restore can itself be undone: restoring the snapshot of the edited version.
        undo = await client.post(
            RESTORE, json={"base_version": version, "snapshot_id": listed[0]["id"]}
        )
        assert undo.status_code == 200
        assert path.read_bytes() == before_restore
        assert (await _state(client))["profile"]["summary"] == "Edited summary of the candidate."
        # Undoing a restore saves the restored bytes away as a snapshot of their own.
        assert [item["version"] for item in await _history(client)] == [
            original_version,
            edited,
            original_version,
        ]
        assert [item["current"] for item in await _history(client)] == [False, True, False]


async def test_unknown_snapshot_404(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    before = path.read_bytes()
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)

        for snapshot_id in ("20990101T000000000000Z-000000000000", "%2e%2e", "not-a-snapshot"):
            view = await client.get(f"{HISTORY}/{snapshot_id}")
            assert view.status_code == 404
            assert view.json()["code"] == "snapshot_not_found"
            restore = await client.post(
                RESTORE, json={"base_version": state["version"], "snapshot_id": snapshot_id}
            )
            assert restore.status_code == 404
            assert restore.json()["code"] == "snapshot_not_found"

        assert path.read_bytes() == before
        assert await _history(client) == []


async def test_snapshot_view_shows_changes(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    original_version = file_version(path.read_bytes())
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        await _save_summary(client, "Edited summary of the candidate.")
        listed = await _history(client)
        snapshot_id = listed[0]["id"]

        response = await client.get(f"{HISTORY}/{snapshot_id}")

        assert response.status_code == 200
        body = response.json()
        assert body["snapshot"]["id"] == snapshot_id
        assert body["snapshot"]["version"] == original_version
        assert body["problems"] == []
        assert body["profile"]["summary"] == _private_data()["summary"]
        assert [change["path"] for change in body["changes"]] == ["summary"]
        assert body["changes"][0]["before"] == "Edited summary of the candidate."
        assert body["changes"][0]["after"] == _private_data()["summary"]
        assert response.headers["cache-control"] == "private, no-store"
        assert "Private Person" not in response.headers.get("content-type", "")
        assert (await _state(client))["profile"]["summary"] == "Edited summary of the candidate."


def _write_snapshot(path: Path, name: str, text: str) -> Path:
    folder = path.parent / "history" / path.stem
    folder.mkdir(parents=True, exist_ok=True)
    snapshot = folder / f"{name}.yaml"
    snapshot.write_text(text, encoding="utf-8")
    return snapshot


async def test_restore_invalid_snapshot_422(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    before = path.read_bytes()
    broken = _private_data()
    broken["identity"]["headline"] = "Chief Wizard"
    _write_snapshot(path, "20240101T000000000000Z-aaaaaaaaaaaa", dump_yaml(broken))
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        listed = await _history(client)
        snapshot_id = listed[0]["id"]

        view = await client.get(f"{HISTORY}/{snapshot_id}")
        assert view.status_code == 200
        body = view.json()
        assert body["profile"] is None
        assert ["identity", "headline"] in [problem["loc"] for problem in body["problems"]]
        assert body["changes"] == []

        restore = await client.post(
            RESTORE, json={"base_version": state["version"], "snapshot_id": snapshot_id}
        )
        assert restore.status_code == 422
        assert restore.json()["code"] == "snapshot_invalid"
        assert path.read_bytes() == before
        assert (await _state(client))["version"] == state["version"]


async def test_restore_with_stale_version_is_409(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        await _save_summary(client, "Edited summary of the candidate.")
        listed = await _history(client)
        before = path.read_bytes()
        state = await _state(client)
        path.write_bytes(before.replace(b"Edited summary", b"Changed by hand"))

        restore = await client.post(
            RESTORE,
            json={"base_version": state["version"], "snapshot_id": listed[0]["id"]},
        )

        assert restore.status_code == 409
        assert restore.json()["code"] == "profile_conflict"
        assert restore.json()["version"] == file_version(path.read_bytes())


async def test_non_admin_cannot_read_history(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await register(client, "user@example.com")
        private = await client.get(HISTORY)
        assert private.status_code == 404
        assert private.json()["code"] == "not_found"
        assert "Private Person" not in private.text
        detail = await client.get(f"{HISTORY}/20240101T000000000000Z-aaaaaaaaaaaa")
        assert detail.status_code == 404
        restore = await client.post(
            RESTORE,
            json={"base_version": "000000000000", "snapshot_id": "x"},
        )
        assert restore.status_code == 404

    public = _app(db_settings, PUBLIC)
    async with _client(public) as client:
        await register(client, "user@example.com")
        forbidden = await client.get(HISTORY)
        assert forbidden.status_code == 403
        assert forbidden.json()["code"] == "forbidden"
        detail = await client.get(f"{HISTORY}/20240101T000000000000Z-aaaaaaaaaaaa")
        assert detail.status_code == 403
        restore = await client.post(
            RESTORE,
            json={"base_version": "000000000000", "snapshot_id": "x"},
        )
        assert restore.status_code == 403
