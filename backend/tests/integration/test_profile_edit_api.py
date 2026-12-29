"""Integration tests for `GET /api/v1/profile/edit` (4.2): editor state and permissions."""

import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.core.settings import Settings
from app.main import create_app
from app.models.chat import AgentRun, Artifact
from app.models.user import User
from app.profile.store import file_version
from app.profile.yaml_io import dump_yaml, load_yaml_text, to_plain
from tests.integration.conftest import committed_profile_digests, new_client
from tests.integration.helpers import register, set_role
from tests.integration.model_helpers import gated_success_model, use_model
from tests.integration.runs_helpers import (
    INPUT,
    new_conversation,
    post_input,
    runs_of,
)

pytestmark = pytest.mark.integration

PROFILES = Path(__file__).resolve().parents[2] / "profiles"
SYNTHETIC = PROFILES / "example.synthetic.yaml"
PUBLIC = PROFILES / "tommaso-terrin.public.yaml"
EDIT = "/api/v1/profile/edit"
SAVE = "/api/v1/profile"
PREVIEW = "/api/v1/cv/preview"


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
        assert body["proposal_cost"] == app.state.settings.credits_cv_edit_cost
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


# --- preview and save (4.3) ----------------------------------------------------------------

MIDDLE_DOT = chr(0xB7)


async def _state(client: httpx.AsyncClient) -> dict[str, Any]:
    response = await client.get(EDIT)
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


async def _preview(client: httpx.AsyncClient, draft: dict[str, Any]) -> httpx.Response:
    return await client.post(PREVIEW, json={"draft": draft})


async def _save(
    client: httpx.AsyncClient, base_version: str, draft: dict[str, Any]
) -> httpx.Response:
    return await client.put(SAVE, json={"base_version": base_version, "draft": draft})


def _history_folder(path: Path) -> Path:
    return path.parent / "history" / path.stem


def _new_experience() -> dict[str, Any]:
    return {
        "id": None,
        "kind": "job",
        "org": "Globex",
        "role": "Data Engineer",
        "start": "2023-01",
        "end": None,
        "description": "Built data pipelines.",
        "details": [{"id": None, "text": "Cut batch time by half."}],
    }


async def test_preview_writes_nothing(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    before = path.read_bytes()
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        draft = state["profile"]
        draft["summary"] = "A previewed summary of the private candidate."
        draft["experience"].append(_new_experience())

        responses = [await _preview(client, draft) for _ in range(3)]

        for response in responses:
            assert response.status_code == 200
            body = response.json()
            assert body["version"] == state["version"]
            assert "A previewed summary of the private candidate." in body["html"]
            assert response.headers["x-content-type-options"] == "nosniff"
            assert "no-store" in response.headers["cache-control"]
            assert "summary" in [change["path"] for change in body["changes"]]
            assert body["new_ids"]
        assert path.read_bytes() == before
        assert not _history_folder(path).exists()
        assert (await _state(client))["version"] == state["version"]
        assert app.state.profile_store.current.version == state["version"]


async def test_save_then_cv_shows_new_text_and_new_title_version(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        draft = state["profile"]
        draft["summary"] = "A saved summary of the private candidate."

        response = await _save(client, state["version"], draft)

        assert response.status_code == 200
        version = response.json()["version"]
        assert version != state["version"]
        assert version == file_version(path.read_bytes())
        cv = await client.get("/api/v1/cv")
        assert cv.status_code == 200
        assert "A saved summary of the private candidate." in cv.text
        assert f"CV {MIDDLE_DOT} {version}</title>" in cv.text
        assert f"CV {MIDDLE_DOT} {state['version']}</title>" not in cv.text
        assert (await _state(client))["version"] == version
        assert len(list(_history_folder(path).glob("*.yaml"))) == 1


async def test_save_with_stale_version_is_409_and_file_untouched(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    before = path.read_bytes()
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        draft = state["profile"]
        draft["summary"] = "A summary that must not be written."

        response = await _save(client, "000000000000", draft)

        assert response.status_code == 409
        body = response.json()
        assert body["code"] == "profile_conflict"
        assert body["version"] == state["version"]
        assert path.read_bytes() == before
        assert not _history_folder(path).exists()


async def test_invalid_draft_422_field_paths(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    before = path.read_bytes()
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        draft = state["profile"]

        too_many = dict(draft, experience=[_new_experience() for _ in range(13)])
        response = await _save(client, state["version"], too_many)
        assert response.status_code == 422
        assert response.json()["code"] == "profile_invalid"
        assert any(p["loc"] == ["experience"] for p in response.json()["problems"])

        long_summary = dict(draft, summary=" ".join(["word"] * 91))
        response = await _preview(client, long_summary)
        assert response.status_code == 422
        problems = response.json()["problems"]
        assert [p["loc"] for p in problems] == [["summary"]]
        assert "91 words" in problems[0]["msg"]

        bad_headline = dict(draft, identity={"headline": "Chief Wizard"})
        response = await _save(client, state["version"], bad_headline)
        assert response.status_code == 422
        assert ["identity", "headline"] in [p["loc"] for p in response.json()["problems"]]

        extra_field = dict(draft, identity={"headline": draft["identity"]["headline"], "x": 1})
        response = await _preview(client, extra_field)
        assert response.status_code == 422
        assert response.json()["code"] == "profile_invalid"

        assert path.read_bytes() == before
        assert not _history_folder(path).exists()


async def test_preview_and_save_assign_the_same_ids(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        draft = state["profile"]
        position = len(draft["experience"])
        draft["experience"].append(_new_experience())

        preview = await _preview(client, draft)
        assert preview.status_code == 200
        new_ids = preview.json()["new_ids"]
        assert [item["path"] for item in new_ids] == [
            f"experience.{position}",
            f"experience.{position}.details.0",
        ]
        saved = await _save(client, state["version"], draft)
        assert saved.status_code == 200

        after = await _state(client)
        added = after["profile"]["experience"][position]
        assert added["id"] == new_ids[0]["id"]
        assert added["details"][0]["id"] == new_ids[1]["id"]
        assert added["id"] == "exp-globex-data-engineer"
        assert added["details"][0]["id"] == "exp-globex-data-engineer.d1"


async def test_read_only_profile_file_bytes_unchanged(
    db_settings: Settings, tmp_path: Path
) -> None:
    before = PUBLIC.read_bytes()
    app = _app(db_settings, PUBLIC)
    async with _client(app) as client:
        await _admin(app, client)
        state = await _state(client)
        draft = state["profile"]
        draft["summary"] = "A summary that must not be written to a public profile."

        preview = await _preview(client, draft)
        save = await _save(client, state["version"], draft)

        assert preview.status_code == 409
        assert preview.json()["code"] == "profile_read_only"
        assert save.status_code == 409
        assert save.json()["code"] == "profile_read_only"
    assert PUBLIC.read_bytes() == before
    assert not _history_folder(PUBLIC).exists()


def test_committed_profiles_unchanged_after_suite(
    committed_profiles_before: dict[str, str],
) -> None:
    assert set(committed_profiles_before) == {
        "TEMPLATE.yaml",
        "example.synthetic.yaml",
        "tommaso-terrin.public.yaml",
    }
    assert committed_profile_digests() == committed_profiles_before


async def _wait_running(app: FastAPI, conversation: str) -> None:
    for _ in range(300):
        if any(run.status == "running" for run in await runs_of(app, conversation)):
            return
        await asyncio.sleep(0.02)
    raise AssertionError("the run never started")


async def _runs(app: FastAPI, conversation: str) -> list[AgentRun]:
    return sorted(await runs_of(app, conversation), key=lambda run: run.created_at)


async def _report_html(app: FastAPI, client: httpx.AsyncClient, run: AgentRun) -> str:
    """The report artifact the run rendered with the profile snapshot it started with."""
    async with app.state.sessionmaker() as session:
        artifact = (
            await session.execute(select(Artifact).where(Artifact.run_id == run.id))
        ).scalar_one()
    response = await client.get(f"/api/v1/artifacts/{artifact.id}/content")
    assert response.status_code == 200
    return response.text


async def test_run_in_flight_keeps_its_snapshot(
    db_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()
    use_model(monkeypatch, gated_success_model(gate))
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        conversation = await new_conversation(client)
        in_flight = asyncio.create_task(post_input(client, conversation, INPUT))
        await _wait_running(app, conversation)

        state = await _state(client)
        draft = state["profile"]
        for item in draft["experience"]:
            item["org"] = "NewCo"
        saved = await _save(client, state["version"], draft)
        assert saved.status_code == 200
        assert app.state.profile_store.current.profile.experience[0].org == "NewCo"

        gate.set()
        response = await in_flight
        assert response.status_code == 200
        await app.state.run_executor.wait_idle()
        first = (await _runs(app, conversation))[0]
        assert first.status == "succeeded"
        first_report = await _report_html(app, client, first)
        assert "Senior Backend Engineer at Contoso Logistics (fictional)" in first_report
        assert "at NewCo" not in first_report

        second_response = await post_input(client, conversation, INPUT)
        assert second_response.status_code == 200
        await app.state.run_executor.wait_idle()
        runs = await _runs(app, conversation)
        assert len(runs) == 2
        second_report = await _report_html(app, client, runs[-1])
        assert "Senior Backend Engineer at NewCo" in second_report


def _cited_ids(run: AgentRun) -> set[str]:
    """Every evidence id the run's grounded output points at."""
    output: dict[str, Any] = run.output or {}
    return {
        identifier
        for posting in output.get("postings", [])
        for requirement in posting.get("requirements", [])
        for identifier in requirement.get("evidence_ids", [])
    }


async def test_tailor_after_edit_deleting_cited_experience_succeeds(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        conversation = await new_conversation(client)
        assert (await post_input(client, conversation, INPUT)).status_code == 200
        await app.state.run_executor.wait_idle()
        source = (await _runs(app, conversation))[0]
        assert source.status == "succeeded"
        cited = _cited_ids(source)
        assert any(identifier.startswith("exp-") for identifier in cited)

        state = await _state(client)
        draft = state["profile"]
        before = len(draft["experience"])
        draft["experience"] = [
            item
            for item in draft["experience"]
            if item["id"] not in cited
            and not any(detail["id"] in cited for detail in item["details"])
        ]
        assert len(draft["experience"]) < before
        assert (await _save(client, state["version"], draft)).status_code == 200

        tailor = await post_input(
            client,
            conversation,
            {"kind": "tailor", "source_run_id": str(source.id), "posting_index": 1},
        )
        assert tailor.status_code == 200
        await app.state.run_executor.wait_idle()
        runs = await _runs(app, conversation)
        assert len(runs) == 2
        assert runs[-1].status == "succeeded"
        assert runs[-1].output is not None


async def test_create_cv_rejects_removed_headline_option(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        conversation = await new_conversation(client)
        assert (await post_input(client, conversation, INPUT)).status_code == 200
        await app.state.run_executor.wait_idle()
        screening = (await _runs(app, conversation))[0]
        assert screening.status == "succeeded"
        tailor = await post_input(
            client,
            conversation,
            {"kind": "tailor", "source_run_id": str(screening.id), "posting_index": 1},
        )
        assert tailor.status_code == 200
        await app.state.run_executor.wait_idle()
        tailored = (await _runs(app, conversation))[-1]
        assert tailored.status == "succeeded"
        tailored_output: dict[str, Any] = tailored.output or {}
        assert tailored_output

        state = await _state(client)
        draft = state["profile"]
        removed = draft["headline_options"][1]
        draft["headline_options"][1] = f"Data Engineer {MIDDLE_DOT} Pipelines"
        assert (await _save(client, state["version"], draft)).status_code == 200

        def render_input(headline: str) -> dict[str, Any]:
            return {
                "kind": "render_cv",
                "source_run_id": str(tailored.id),
                "summary": tailored_output["summary"],
                "headline": headline,
            }

        rejected = await post_input(client, conversation, render_input(removed))
        assert rejected.status_code == 422
        details = rejected.json()["errors"]
        assert ["body", "input", "headline"] in [detail["loc"] for detail in details]

        accepted = await post_input(
            client, conversation, render_input(f"Data Engineer {MIDDLE_DOT} Pipelines")
        )
        assert accepted.status_code == 200
        await app.state.run_executor.wait_idle()
        runs = await _runs(app, conversation)
        assert runs[-1].status == "succeeded"
        assert runs[-1].output is not None
        assert runs[-1].output["headline"] == f"Data Engineer {MIDDLE_DOT} Pipelines"
