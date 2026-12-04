import hashlib
import uuid

import httpx
import pytest
from fastapi import FastAPI
from pydantic_ai.exceptions import ContentFilterError, ModelHTTPError
from pydantic_ai.models.function import FunctionModel
from sqlalchemy import func, select

from app.agents.prospect import definition
from app.models.chat import AgentRun, Artifact
from app.models.credits import CreditTransaction
from app.modules.credits.service import CreditService
from app.modules.runs.service import RunService
from tests.integration.helpers import register
from tests.integration.model_helpers import failing_model, use_model
from tests.integration.runs_helpers import (
    balance,
    messages_of,
    new_conversation,
    post_brief,
    runs_of,
)

pytestmark = pytest.mark.integration

SECRET = "SECRET-PROVIDER-DETAIL"


async def start_and_finish(app: FastAPI, client: httpx.AsyncClient) -> tuple[str, AgentRun]:
    conv = await new_conversation(client)
    r = await post_brief(client, conv)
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
    assert run.output["opportunity_summary"]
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
    assert [p["type"] for p in assistant.parts] == ["text", "data-artifact"]
    assert assistant.parts[0]["text"] == run.output["opportunity_summary"]
    assert assistant.parts[1]["data"] == {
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
    assert again is False
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert len(await messages_of(app, conv)) == 2
