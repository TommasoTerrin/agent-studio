"""Integration tests for `POST /api/v1/profile/proposals` (5.4): runs, never a write."""

import uuid
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.agents.cv_editor.schemas import RewriteOutput
from app.core.settings import Settings
from app.main import create_app
from app.models.chat import AgentRun, Conversation, Message
from app.models.credits import CreditTransaction
from app.models.user import User
from app.modules.credits.service import CreditService
from app.modules.runs.service import RunService
from app.profile.store import file_version
from app.profile.yaml_io import dump_yaml, load_yaml_text, to_plain
from tests.integration.conftest import PROFILES, new_client
from tests.integration.helpers import make_run, register, set_balance, set_role
from tests.integration.model_helpers import failing_model, use_cv_editor_model
from tests.integration.runs_helpers import balance

pytestmark = pytest.mark.integration

SYNTHETIC = PROFILES / "example.synthetic.yaml"
PUBLIC = PROFILES / "tommaso-terrin.public.yaml"
PROPOSALS = "/api/v1/profile/proposals"
EXP_2 = {"type": "experience", "id": "exp-2"}
# 33 appears nowhere in exp-2's own facts: the model invents the figure on every attempt.
INVALID_REWRITE = RewriteOutput.model_validate(
    {
        "sentences": [
            {
                "text": "Cut PostgreSQL query costs by 33% for the route planning API.",
                "evidence_ids": ["exp-2.d1"],
            }
        ]
    }
).model_dump_json()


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


async def _uid(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


def _body(
    target: dict[str, Any], base_version: str, instruction: str | None = None
) -> dict[str, Any]:
    body: dict[str, Any] = {"target": target, "base_version": base_version}
    if instruction is not None:
        body["instruction"] = instruction
    return body


async def _run(app: FastAPI, run_id: str) -> AgentRun:
    async with app.state.sessionmaker() as session:
        return (
            await session.execute(select(AgentRun).where(AgentRun.id == uuid.UUID(run_id)))
        ).scalar_one()


async def _ledger(app: FastAPI, run_id: uuid.UUID) -> list[tuple[str, int]]:
    async with app.state.sessionmaker() as session:
        rows = (
            await session.execute(
                select(CreditTransaction.type, CreditTransaction.amount)
                .where(CreditTransaction.run_id == run_id)
                .order_by(CreditTransaction.created_at)
            )
        ).all()
        return [(t, a) for t, a in rows]


async def _agent_conversations(app: FastAPI, agent_id: str = "cv-editor") -> list[Conversation]:
    async with app.state.sessionmaker() as session:
        rows = await session.execute(select(Conversation).where(Conversation.agent_id == agent_id))
        return list(rows.scalars())


async def _runs(app: FastAPI, uid: uuid.UUID) -> list[AgentRun]:
    async with app.state.sessionmaker() as session:
        rows = await session.execute(select(AgentRun).where(AgentRun.user_id == uid))
        return list(rows.scalars())


async def _messages(app: FastAPI, run_id: uuid.UUID, role: str = "assistant") -> list[Message]:
    async with app.state.sessionmaker() as session:
        rows = await session.execute(
            select(Message)
            .where(Message.run_id == run_id, Message.role == role)
            .order_by(Message.seq)
        )
        return list(rows.scalars())


async def test_debit_one_credit(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await set_balance(app, uid, 5)
        version = file_version(path.read_bytes())
        response = await client.post(PROPOSALS, json=_body(EXP_2, version))
        assert response.status_code == 202
        started = response.json()
        await app.state.run_executor.wait_idle()

        assert await balance(client) == 4
        run = await _run(app, started["run_id"])
        assert run.status == "succeeded"
        assert run.agent_id == "cv-editor"
        assert run.conversation_id == uuid.UUID(started["conversation_id"])
        assert await _ledger(app, run.id) == [("run_debit", -1)]
        assert response.headers["cache-control"] == "private, no-store"


async def test_failure_refunds_exactly_once(
    db_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    use_cv_editor_model(monkeypatch, failing_model(text=INVALID_REWRITE))
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await set_balance(app, uid, 5)
        version = file_version(path.read_bytes())
        response = await client.post(PROPOSALS, json=_body(EXP_2, version))
        assert response.status_code == 202
        await app.state.run_executor.wait_idle()

        run = await _run(app, response.json()["run_id"])
        assert run.status == "failed"
        assert run.error_code == "agent_output_invalid"
        assert await _ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
        assert sum(amount for _, amount in await _ledger(app, run.id)) == 0
        assert await balance(client) == 5
        (assistant,) = await _messages(app, run.id)
        assert assistant.role == "assistant"
        assert "refunded" in assistant.parts[0]["text"]


async def test_insufficient_credits_402_persists_nothing(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await set_balance(app, uid, 0)
        version = file_version(path.read_bytes())
        response = await client.post(PROPOSALS, json=_body(EXP_2, version))
        assert response.status_code == 402
        assert response.json()["code"] == "insufficient_credits"
        assert await balance(client) == 0
        assert await _runs(app, uid) == []
        assert await _agent_conversations(app) == []


async def test_run_in_progress_409(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await make_run(app, uid, status="running")
        before = await balance(client)
        version = file_version(path.read_bytes())
        response = await client.post(PROPOSALS, json=_body(EXP_2, version))
        assert response.status_code == 409
        assert response.json()["code"] == "run_in_progress"
        assert await balance(client) == before
        assert len(await _runs(app, uid)) == 1
        assert await _agent_conversations(app) == []


async def test_read_only_profile_409_no_debit(db_settings: Settings) -> None:
    before = PUBLIC.read_bytes()
    app = _app(db_settings, PUBLIC)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await set_balance(app, uid, 5)
        response = await client.post(PROPOSALS, json=_body(EXP_2, file_version(before)))
        assert response.status_code == 409
        assert response.json()["code"] == "profile_read_only"
        assert await balance(client) == 5
        assert await _runs(app, uid) == []
        assert await _agent_conversations(app) == []
    assert PUBLIC.read_bytes() == before


async def test_non_admin_404_no_debit(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await register(client, "user@example.com")
        uid = await _uid(client)
        await set_balance(app, uid, 5)
        version = file_version(path.read_bytes())
        response = await client.post(PROPOSALS, json=_body(EXP_2, version))
        assert response.status_code == 404
        assert response.json()["code"] == "not_found"
        assert "Private Person" not in response.text
        assert await balance(client) == 5
        assert await _runs(app, uid) == []
        assert await _agent_conversations(app) == []


async def test_unknown_target_422_no_debit(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await set_balance(app, uid, 5)
        version = file_version(path.read_bytes())
        response = await client.post(
            PROPOSALS, json=_body({"type": "experience", "id": "exp-999"}, version)
        )
        assert response.status_code == 422
        assert response.json()["code"] == "invalid_target"
        assert await balance(client) == 5
        assert await _runs(app, uid) == []
        assert await _agent_conversations(app) == []


async def test_stale_version_409_no_debit(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        await set_balance(app, uid, 5)
        current = file_version(path.read_bytes())
        response = await client.post(PROPOSALS, json=_body(EXP_2, "000000000000"))
        assert response.status_code == 409
        body = response.json()
        assert body["code"] == "profile_conflict"
        assert body["version"] == current
        assert await balance(client) == 5
        assert await _runs(app, uid) == []
        assert await _agent_conversations(app) == []


async def test_proposal_never_writes_the_profile(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    before = path.read_bytes()
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        version = file_version(before)
        response = await client.post(PROPOSALS, json=_body(EXP_2, version, "Make it shorter."))
        assert response.status_code == 202
        await app.state.run_executor.wait_idle()

        assert path.read_bytes() == before
        assert file_version(path.read_bytes()) == version
        run = await _run(app, response.json()["run_id"])
        output = run.output or {}
        assert output["target"] == EXP_2
        assert output["base_version"] == version
        description = _private_data()["experience"][1]["description"]
        assert output["before"] == " ".join(description.split())
        assert output["text"] == output["before"]
        assert output["why"][0]["evidence"][0]["id"] == "exp-2"
        assert output["chars"] == len(output["text"])

        (assistant,) = await _messages(app, run.id)
        parts = {part["type"]: part for part in assistant.parts}
        assert parts["data-rewrite-proposal"]["data"]["run_id"] == str(run.id)
        assert parts["data-rewrite-proposal"]["data"]["text"] == output["text"]


async def test_second_request_reuses_the_hidden_conversation(
    db_settings: Settings, tmp_path: Path
) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        await set_balance(app, await _uid(client), 5)
        version = file_version(path.read_bytes())
        first = await client.post(PROPOSALS, json=_body(EXP_2, version))
        await app.state.run_executor.wait_idle()
        second = await client.post(PROPOSALS, json=_body({"type": "summary"}, version))
        await app.state.run_executor.wait_idle()
        assert first.status_code == second.status_code == 202
        assert first.json()["conversation_id"] == second.json()["conversation_id"]

        conversations = await _agent_conversations(app)
        assert len(conversations) == 1
        listed = (await client.get("/api/v1/conversations")).json()
        assert listed["items"] == [] and listed["total"] == 0
        hidden = await client.get(f"/api/v1/conversations/{first.json()['conversation_id']}")
        assert hidden.status_code == 200
        assert len(hidden.json()["messages"]) == 4
        assert first.json()["run_id"] != second.json()["run_id"]


async def test_idempotent_refund_on_recovery(db_settings: Settings, tmp_path: Path) -> None:
    path = _private_path(tmp_path)
    app = _app(db_settings, path)
    async with _client(app) as client:
        await _admin(app, client)
        uid = await _uid(client)
        run_id = await make_run(app, uid, status="running", agent_id="cv-editor")
        async with app.state.sessionmaker() as session:
            await CreditService(session).debit_for_run(uid, run_id, 1)
            await session.commit()
        assert await balance(client) == 9

        async with app.state.sessionmaker() as session:
            service = RunService(session, app.state.agent_registry)
            assert await service.recover_interrupted() == 1
            assert await service.recover_interrupted() == 0

        assert await _ledger(app, run_id) == [("run_debit", -1), ("run_refund", 1)]
        assert await balance(client) == 10
        run = await _run(app, str(run_id))
        assert run.status == "failed"
        assert run.error_code == "run_interrupted"
