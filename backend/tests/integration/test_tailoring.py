"""End-to-end tailor runs (spec cv-tailoring): credits, parts, and source validation."""

import json
import uuid
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.agents.screening.inputs import Posting
from app.agents.screening.offline import make_test_analysis
from app.agents.screening.schemas import ScreeningResult
from app.agents.screening.scoring import ground_posting, rank
from app.models.chat import AgentRun, Artifact
from app.models.credits import CreditTransaction
from app.profile import EvidenceIndex, load_profile
from tests.integration.helpers import register, set_balance
from tests.integration.model_helpers import failing_model, use_model
from tests.integration.runs_helpers import (
    INPUT,
    balance,
    insert_succeeded_run,
    messages_of,
    new_conversation,
    post_input,
    runs_of,
)

pytestmark = pytest.mark.integration

PROFILE = load_profile("profiles/example.synthetic.yaml")
INDEX = EvidenceIndex.from_profile(PROFILE)


async def user_id(client: httpx.AsyncClient) -> uuid.UUID:
    return uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])


def screening_output() -> dict[str, Any]:
    """The offline ScreeningResult for runs_helpers.INPUT (grounded and ranked)."""
    first = INPUT["postings"][0]
    prompt = f"<job_posting>\n{first['text']}\n</job_posting>"
    analysis = make_test_analysis(PROFILE, prompt)
    posting = Posting(text=first["text"], label=first["label"])
    grounded = ground_posting(1, posting, analysis, INDEX, PROFILE)
    return ScreeningResult(postings=rank([grounded])).model_dump(mode="json")


async def seed_screening(app: FastAPI, conversation_id: str, uid: uuid.UUID) -> uuid.UUID:
    """Insert a succeeded screening run directly (no model) to serve as the tailor source."""
    async with app.state.sessionmaker() as session:
        run = await insert_succeeded_run(
            session, uid, uuid.UUID(conversation_id), INPUT, screening_output()
        )
        await session.commit()
        return run.id


def tailor_input(source_run_id: str, posting_index: int = 1) -> dict[str, Any]:
    return {"kind": "tailor", "source_run_id": source_run_id, "posting_index": posting_index}


async def latest_run(app: FastAPI, conversation_id: str) -> AgentRun:
    async with app.state.sessionmaker() as session:
        result = await session.execute(
            select(AgentRun)
            .where(AgentRun.conversation_id == uuid.UUID(conversation_id))
            .order_by(AgentRun.created_at.desc())
            .limit(1)
        )
        return result.scalar_one()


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


async def start_and_finish(
    app: FastAPI, client: httpx.AsyncClient, conversation_id: str, input_data: dict[str, Any]
) -> AgentRun:
    r = await post_input(client, conversation_id, input_data)
    assert r.status_code == 200
    await app.state.run_executor.wait_idle()
    return await latest_run(app, conversation_id)


async def test_tailor_debits_tailor_cost(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    await set_balance(app, uid, 5)
    conv = await new_conversation(client)
    source_id = await seed_screening(app, conv, uid)

    run = await start_and_finish(app, client, conv, tailor_input(str(source_id)))

    assert run.status == "succeeded"
    assert run.agent_id == "job-screening"
    assert run.input["kind"] == "tailor"
    assert await ledger(app, run.id) == [("run_debit", -1)]
    assert await balance(client) == 4


async def test_tailor_run_has_no_artifact_and_stores_proposal_part(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    source_id = await seed_screening(app, conv, uid)

    run = await start_and_finish(app, client, conv, tailor_input(str(source_id)))

    assert run.status == "succeeded"
    output = run.output
    assert output is not None
    assert output["source_run_id"] == str(source_id)
    assert output["posting_index"] == 1
    assert output["posting_name"] == "Acme - AI Engineer"
    assert output["word_count"] == len(output["summary"].split())
    assert 60 <= output["word_count"] <= 90
    assert output["headline"] in PROFILE.headline_options
    async with app.state.sessionmaker() as session:
        artifacts = (
            (await session.execute(select(Artifact).where(Artifact.run_id == run.id)))
            .scalars()
            .all()
        )
    assert artifacts == []
    _, assistant = await messages_of(app, conv)
    assert [part["type"] for part in assistant.parts] == ["text", "data-summary-proposal"]
    assert "Proposed summary for Acme - AI Engineer:" in assistant.parts[0]["text"]
    proposal = assistant.parts[1]["data"]
    assert proposal["run_id"] == str(run.id)
    assert proposal["source_run_id"] == str(source_id)
    assert proposal["summary"] == output["summary"]
    assert proposal["headline"] == output["headline"]
    assert proposal["sentences"]


async def test_tailor_unknown_posting_is_422_nothing_debited(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    source_id = await seed_screening(app, conv, uid)

    r = await post_input(client, conv, tailor_input(str(source_id), 2))

    assert r.status_code == 422
    assert r.json()["code"] == "invalid_source_run"
    assert [run.id for run in await runs_of(app, conv)] == [source_id]
    assert [m for m in await messages_of(app, conv) if m.role == "user"] == []
    assert await balance(client) == 10


async def test_tailor_source_from_other_conversation_is_404(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    other = await new_conversation(client)
    source_id = await seed_screening(app, other, uid)

    r = await post_input(client, conv, tailor_input(str(source_id)))

    assert r.status_code == 404
    assert r.json()["code"] == "source_run_not_found"
    assert await runs_of(app, conv) == []
    assert await messages_of(app, conv) == []
    assert await balance(client) == 10


async def test_tailor_failed_source_is_422(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    async with app.state.sessionmaker() as session:
        source = await insert_succeeded_run(
            session, uid, uuid.UUID(conv), INPUT, screening_output()
        )
        source.status = "failed"
        await session.commit()
        source_id = source.id

    r = await post_input(client, conv, tailor_input(str(source_id)))

    assert r.status_code == 422
    assert r.json()["code"] == "invalid_source_run"
    assert [run.id for run in await runs_of(app, conv)] == [source_id]
    assert await balance(client) == 10


def too_long_output() -> str:
    """A valid-shaped proposal of 120 words: over the 90-word summary limit."""
    sentence = " ".join(["Led"] * 60)
    return json.dumps(
        {
            "headline": PROFILE.headline_options[0],
            "sentences": [
                {"text": sentence, "requirement_refs": [1], "evidence_ids": ["exp-1"]},
                {"text": sentence, "requirement_refs": [1], "evidence_ids": ["exp-1"]},
            ],
        }
    )


async def test_tailor_failure_is_refunded(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    source_id = await seed_screening(app, conv, uid)
    use_model(monkeypatch, failing_model(text=too_long_output()))

    run = await start_and_finish(app, client, conv, tailor_input(str(source_id)))

    assert run.status == "failed"
    assert run.error_code == "agent_output_invalid"
    assert await ledger(app, run.id) == [("run_debit", -1), ("run_refund", 1)]
    assert await balance(client) == 10
    _, assistant = await messages_of(app, conv)
    assert "refunded" in assistant.parts[0]["text"]


async def test_old_screening_input_without_kind_still_runs(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await new_conversation(client)

    r = await post_input(client, conv, INPUT)

    assert r.status_code == 200
    await app.state.run_executor.wait_idle()
    run = await latest_run(app, conv)
    assert run.status == "succeeded"
    assert run.input["kind"] == "screen"
    assert run.output is not None
    assert run.output["postings"]
