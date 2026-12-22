import asyncio
import hashlib
import uuid
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel, SecretStr
from pydantic_ai.exceptions import ContentFilterError, ModelHTTPError
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.registry import (
    AgentArtifact,
    AgentExecutionError,
    AgentResult,
    AgentRunContext,
    DataPart,
    SourceRun,
)
from app.agents.screening import definition
from app.models.chat import AgentRun, Artifact
from app.models.credits import CreditTransaction
from app.modules.conversations.service import ConversationService
from app.modules.credits.service import CreditService
from app.modules.runs.executor import RunExecutor
from app.modules.runs.service import Failed, RunService
from tests.integration.helpers import register
from tests.integration.model_helpers import failing_model, gated_success_model, use_model
from tests.integration.runs_helpers import (
    balance,
    messages_of,
    new_conversation,
    payload,
    post_input,
    runs_of,
)
from tests.integration.stream_helpers import open_stream

pytestmark = pytest.mark.integration

SECRET = "SECRET-PROVIDER-DETAIL"


class FreeInput(BaseModel):
    pass


class FreeAgent:
    """A zero-cost agent that always fails, to exercise uncharged failure texts."""

    id = "free-agent"
    name = "Free"
    description = "Fails for free."
    credit_cost = 0
    cost_unit_size = 1
    input_model = FreeInput

    @property
    def action_costs(self) -> dict[str, int]:
        return {}

    def credit_cost_for(self, input: BaseModel) -> int:
        return 0

    def conversation_title(self, input: BaseModel) -> str:
        return "Free"

    def source_run_id(self, input: BaseModel) -> uuid.UUID | None:
        return None

    def check_source(self, input: BaseModel, source: SourceRun) -> None:
        return None

    def check_input(self, input: BaseModel) -> None:
        return None

    def requires_admin(self, input: BaseModel) -> bool:
        return False

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        raise AgentExecutionError("agent_output_invalid", "The model produced no valid output.")


class NoteAgent:
    """Succeeds with a data part and no document."""

    id = "note-agent"
    name = "Note"
    description = "Notes something."
    credit_cost = 0
    cost_unit_size = 1
    input_model = FreeInput

    @property
    def action_costs(self) -> dict[str, int]:
        return {}

    def credit_cost_for(self, input: BaseModel) -> int:
        return 0

    def conversation_title(self, input: BaseModel) -> str:
        return "Note"

    def source_run_id(self, input: BaseModel) -> uuid.UUID | None:
        return None

    def check_source(self, input: BaseModel, source: SourceRun) -> None:
        return None

    def check_input(self, input: BaseModel) -> None:
        return None

    def requires_admin(self, input: BaseModel) -> bool:
        return False

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        return AgentResult(
            output=FreeInput(),
            model_name="none",
            summary="Noted.",
            parts=[DataPart("note", {"note": "hi"})],
        )


class DocumentedNoteAgent(NoteAgent):
    """Succeeds with a data part and a document."""

    id = "doc-note-agent"

    async def execute(self, input: BaseModel, ctx: AgentRunContext) -> AgentResult:
        return AgentResult(
            output=FreeInput(),
            model_name="none",
            summary="Documented.",
            artifact=AgentArtifact(b"<html>note</html>", "text/html", "Note document"),
            parts=[DataPart("note", {"note": "hi"})],
        )


async def start_and_finish(app: FastAPI, client: httpx.AsyncClient) -> tuple[str, AgentRun]:
    conv = await new_conversation(client)
    r = await post_input(client, conv)
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    return conv, run


async def ledger(app: FastAPI, run_id: uuid.UUID) -> list[tuple[str, int]]:
    async with app.state.sessionmaker() as session:
        rows = (
            await session.execute(
                select(CreditTransaction.type, CreditTransaction.amount)
                .where(CreditTransaction.run_id == run_id)
                .order_by(CreditTransaction.created_at)
            )
        ).all()
        return [(t, a) for t, a in rows]


async def test_success_persists_run_artifact_message_and_keeps_the_debit(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv, run = await start_and_finish(app, client)
    assert run.status == "succeeded"
    assert run.model == "test"
    assert run.ended_at is not None
    assert run.output is not None
    assert run.output["postings"]
    assert run.usage is not None
    assert run.error_code is None
    async with app.state.sessionmaker() as session:
        artifact = (
            await session.execute(select(Artifact).where(Artifact.run_id == run.id))
        ).scalar_one()
    data = app.state.artifact_storage.open(artifact.storage_key)
    assert hashlib.sha256(data).hexdigest() == artifact.sha256
    assert artifact.size_bytes == len(data)
    assert b"<html" in data
    user_message, assistant = await messages_of(app, conv)
    assert (user_message.seq, user_message.role, assistant.seq, assistant.role) == (
        1,
        "user",
        2,
        "assistant",
    )
    assert assistant.run_id == run.id
    assert [p["type"] for p in assistant.parts] == [
        "text",
        "data-screening",
        "data-artifact",
    ]
    assert "1. Acme - AI Engineer" in assistant.parts[0]["text"]
    assert assistant.parts[1]["data"] == {
        "run_id": str(run.id),
        "postings": [{"index": 1, "name": "Acme - AI Engineer", "score": 100, "rank": 1}],
    }
    assert assistant.parts[2]["data"] == {
        "id": str(artifact.id),
        "title": artifact.title,
        "mime_type": "text/html",
    }
    assert await ledger(app, run.id) == [("run_debit", -1)]
    assert await balance(client) == 9


@pytest.mark.parametrize(
    ("model", "code"),
    [
        (failing_model(lambda: ModelHTTPError(500, "claude", SECRET)), "agent_provider_error"),
        (failing_model(lambda: ContentFilterError(SECRET)), "agent_refused"),
        (failing_model(text='{"nope": true}'), "agent_output_invalid"),
        (failing_model(sleep=5), "agent_timeout"),
        (failing_model(lambda: RuntimeError(SECRET)), "agent_unexpected_error"),
    ],
    ids=["provider", "refusal", "invalid", "timeout", "unexpected-in-model"],
)
async def test_each_failure_leaves_a_refunded_consistent_state(
    app: FastAPI,
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    model: FunctionModel,
    code: str,
) -> None:
    app.state.settings.agent_timeout_seconds = 0.3
    use_model(monkeypatch, model)
    await register(client)
    conv, run = await start_and_finish(app, client)
    assert run.status == "failed"
    assert run.error_code == code
    assert run.error_message
    assert SECRET not in run.error_message
    assert run.ended_at is not None
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert await balance(client) == 10
    async with app.state.sessionmaker() as session:
        assert await CreditService(session).ledger_sum(run.user_id) == 10
        artifacts = (await session.execute(select(func.count()).select_from(Artifact))).scalar_one()
    assert artifacts == 0
    _, assistant = await messages_of(app, conv)
    assert assistant.run_id == run.id
    (part,) = assistant.parts
    assert code in part["text"]
    assert "refunded" in part["text"]
    assert SECRET not in part["text"]


async def test_failed_zero_cost_run_says_no_credit_charged(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    app.state.agent_registry.register(FreeAgent())
    conv = await new_conversation(client, "free-agent")
    r = await client.post(f"/api/v1/conversations/{conv}/messages", json=payload(input={}))
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    assert run.status == "failed"
    assert run.error_code == "agent_output_invalid"
    assert await ledger(app, run.id) == []
    assert await balance(client) == 10
    _, assistant = await messages_of(app, conv)
    (part,) = assistant.parts
    assert "No credit was charged" in part["text"]
    assert "refund" not in part["text"].lower()


async def test_run_without_artifact_succeeds(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    app.state.agent_registry.register(NoteAgent())
    conv = await new_conversation(client, "note-agent")
    r = await client.post(f"/api/v1/conversations/{conv}/messages", json=payload(input={}))
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    assert run.status == "succeeded"
    assert run.model == "none"
    async with app.state.sessionmaker() as session:
        artifacts = (
            (await session.execute(select(Artifact).where(Artifact.run_id == run.id)))
            .scalars()
            .all()
        )
    assert artifacts == []
    _, assistant = await messages_of(app, conv)
    assert assistant.parts == [
        {"type": "text", "text": "Noted."},
        {"type": "data-note", "data": {"note": "hi"}},
    ]


async def test_data_parts_precede_artifact(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    app.state.agent_registry.register(DocumentedNoteAgent())
    conv = await new_conversation(client, "doc-note-agent")
    r = await client.post(f"/api/v1/conversations/{conv}/messages", json=payload(input={}))
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    assert run.status == "succeeded"
    _, assistant = await messages_of(app, conv)
    assert [p["type"] for p in assistant.parts] == ["text", "data-note", "data-artifact"]
    assert assistant.parts[1]["data"] == {"note": "hi"}
    async with app.state.sessionmaker() as session:
        artifact = (
            await session.execute(select(Artifact).where(Artifact.run_id == run.id))
        ).scalar_one()
    assert assistant.parts[2]["data"]["id"] == str(artifact.id)


async def test_missing_compatible_base_url_fails_not_configured_and_refunds(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    app.state.settings.agent_model = "openai-compatible:openai/gpt-4o-mini"
    app.state.settings.openai_compatible_base_url = None
    app.state.settings.openai_compatible_api_key = SecretStr("sk-secret-123")
    await register(client)
    _, run = await start_and_finish(app, client)
    assert run.status == "failed"
    assert run.error_code == "agent_not_configured"
    assert run.error_message is not None
    assert "OPENAI_COMPATIBLE_BASE_URL" in run.error_message
    assert "sk-secret-123" not in run.error_message
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert await balance(client) == 10


async def test_unknown_provider_fails_not_configured_and_refunds(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    app.state.settings.agent_model = "anthropic:claude-sonnet-4.6"
    await register(client)
    _, run = await start_and_finish(app, client)
    assert run.status == "failed"
    assert run.error_code == "agent_not_configured"
    assert run.error_message is not None
    assert "openai-compatible" in run.error_message
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert await balance(client) == 10


async def test_unexpected_error_in_the_agent_uses_the_unexpected_code(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(_settings: object, _profile: object = None) -> None:
        raise RuntimeError(SECRET)

    monkeypatch.setattr(definition, "build_model", boom)
    await register(client)
    _, run = await start_and_finish(app, client)
    assert run.status == "failed"
    assert run.error_code == "agent_unexpected_error"
    assert run.error_message is not None
    assert SECRET not in run.error_message
    assert await balance(client) == 10


async def test_failure_finalisation_is_idempotent(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, failing_model(lambda: ModelHTTPError(500, "claude")))
    await register(client)
    conv, run = await start_and_finish(app, client)
    async with app.state.sessionmaker() as session:
        again = await RunService(session, app.state.agent_registry).fail(run.id, "x", "again")
        await session.commit()
    assert again is None
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert len(await messages_of(app, conv)) == 2


def stored_files(app: FastAPI) -> list[str]:
    root = Path(app.state.settings.artifact_storage_dir)
    return [str(p) for p in root.rglob("*") if p.is_file()] if root.exists() else []


async def assert_refunded_failure(app: FastAPI, client: httpx.AsyncClient, conv: str, code: str):
    (run,) = await runs_of(app, conv)
    assert run.status == "failed"
    assert run.error_code == code
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert await balance(client) == 10
    async with app.state.sessionmaker() as session:
        artifacts = (await session.execute(select(func.count()).select_from(Artifact))).scalar_one()
    assert artifacts == 0
    assert stored_files(app) == []
    _, assistant = await messages_of(app, conv)
    assert code in assistant.parts[0]["text"]


async def test_failure_while_saving_the_result_refunds_and_removes_the_file(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = ConversationService.append_message
    calls = {"assistant": 0}

    async def flaky(self: ConversationService, conversation: Any, role: str, *a: Any, **k: Any):
        if role == "assistant":
            calls["assistant"] += 1
            if calls["assistant"] == 1:  # the success message; the failure message works
                raise RuntimeError(SECRET)
        return await original(self, conversation, role, *a, **k)

    monkeypatch.setattr(ConversationService, "append_message", flaky)
    await register(client)
    conv, _ = await start_and_finish(app, client)
    await assert_refunded_failure(app, client, conv, "agent_persistence_error")


async def test_failure_to_commit_the_success_removes_the_file(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The success transaction fails at commit: the stored file must not be orphaned."""
    original = RunService.complete_success
    original_commit = AsyncSession.commit
    armed = {"commit": False}

    async def mark(self: RunService, *a: Any, **k: Any) -> Any:
        artifact = await original(self, *a, **k)
        armed["commit"] = True
        return artifact

    async def commit(self: AsyncSession) -> None:
        if armed["commit"]:
            armed["commit"] = False
            await self.rollback()
            raise RuntimeError(SECRET)
        await original_commit(self)

    monkeypatch.setattr(RunService, "complete_success", mark)
    monkeypatch.setattr(AsyncSession, "commit", commit)
    await register(client)
    conv, _ = await start_and_finish(app, client)
    await assert_refunded_failure(app, client, conv, "agent_persistence_error")


async def test_failure_when_the_artifact_row_cannot_be_flushed_removes_the_file(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    original_flush = AsyncSession.flush

    async def flush(self: AsyncSession, *a: Any, **k: Any) -> None:
        if any(isinstance(o, Artifact) for o in self.new):
            raise RuntimeError(SECRET)
        await original_flush(self, *a, **k)

    monkeypatch.setattr(AsyncSession, "flush", flush)
    await register(client)
    conv, _ = await start_and_finish(app, client)
    await assert_refunded_failure(app, client, conv, "agent_persistence_error")


async def test_shutdown_mid_run_fails_and_refunds(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, gated_success_model(asyncio.Event()))  # never released
    await register(client)
    conv = await new_conversation(client)
    stream = await open_stream(app, client, conv)
    assert stream.status == 200
    await stream.next_frame()
    await app.state.run_executor.shutdown()
    await stream.disconnect()
    await assert_refunded_failure(app, client, conv, "run_interrupted")


async def test_failure_finalisation_is_retried_when_the_database_hiccups(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, failing_model(lambda: ModelHTTPError(500, "claude", SECRET)))
    monkeypatch.setattr(RunExecutor, "FAIL_RETRY_DELAYS", (0.01, 0.01))
    original = RunService.fail
    calls = {"n": 0}

    async def flaky(self: RunService, *a: Any, **k: Any) -> Failed | None:
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("connection reset")
        return await original(self, *a, **k)

    monkeypatch.setattr(RunService, "fail", flaky)
    await register(client)
    conv, _ = await start_and_finish(app, client)
    assert calls["n"] == 2
    await assert_refunded_failure(app, client, conv, "agent_provider_error")
    # the user is not blocked by a run left active
    assert (await post_input(client, conv)).status_code == 200
