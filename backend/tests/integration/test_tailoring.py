"""End-to-end tailor runs (spec cv-tailoring): credits, parts, and source validation."""

import json
import uuid
from datetime import UTC, datetime
from html import escape as html_escape
from pathlib import Path
from typing import Any, cast

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import delete, select

from app.agents.screening.inputs import Posting
from app.agents.screening.offline import make_test_analysis
from app.agents.screening.schemas import ScreeningResult
from app.agents.screening.scoring import ground_posting, rank
from app.core.settings import Settings
from app.main import create_app
from app.models.chat import AgentRun, Artifact
from app.models.credits import CreditTransaction
from app.models.user import User
from app.profile import EvidenceIndex, load_profile
from app.profile.yaml_io import load_yaml_text, to_plain
from tests.integration.conftest import ORIGIN
from tests.integration.helpers import register, set_balance, set_role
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


def proposal_output(posting_name: str = "Acme - AI Engineer") -> dict[str, Any]:
    """A valid persisted SummaryProposal (the output of a succeeded tailor run)."""
    summary = "A grounded summary that fits the CV limits and cites only true profile facts."
    return {
        "source_run_id": str(uuid.uuid4()),
        "posting_index": 1,
        "posting_name": posting_name,
        "posting_score": 100,
        "headline": PROFILE.headline_options[0],
        "headline_options": list(PROFILE.headline_options),
        "summary": summary,
        "word_count": len(summary.split()),
        "sentences": [],
    }


async def seed_tailor(app: FastAPI, conversation_id: str, uid: uuid.UUID) -> uuid.UUID:
    async with app.state.sessionmaker() as session:
        run = await insert_succeeded_run(
            session,
            uid,
            uuid.UUID(conversation_id),
            tailor_input(str(uuid.uuid4())),
            proposal_output(),
        )
        await session.commit()
        return run.id


def create_cv_input(source_run_id: str, summary: str, headline: str) -> dict[str, Any]:
    return {
        "kind": "render_cv",
        "source_run_id": source_run_id,
        "summary": summary,
        "headline": headline,
    }


def sample_summary(words: int) -> str:
    base = (
        "Delivered Python services and PostgreSQL data pipelines for product teams in production. "
    )
    return " ".join((base * 10).split()[:words])


async def test_create_cv_with_zero_credits(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    source_id = await seed_screening(app, conv, uid)
    tailor = await start_and_finish(app, client, conv, tailor_input(str(source_id)))
    assert tailor.status == "succeeded"
    proposal = tailor.output
    assert proposal is not None
    await set_balance(app, uid, 0)

    run = await start_and_finish(
        app,
        client,
        conv,
        create_cv_input(str(tailor.id), proposal["summary"], proposal["headline"]),
    )

    assert run.status == "succeeded"
    assert run.model == "none"
    assert await ledger(app, run.id) == []
    assert await balance(client) == 0
    output = run.output
    assert output is not None
    assert output["source_run_id"] == str(tailor.id)
    assert output["summary"] == proposal["summary"]
    assert output["headline"] == proposal["headline"]
    async with app.state.sessionmaker() as session:
        artifact = (
            await session.execute(select(Artifact).where(Artifact.run_id == run.id))
        ).scalar_one()
    html = app.state.artifact_storage.open(artifact.storage_key).decode("utf-8")
    assert proposal["summary"] in html
    assert html_escape(proposal["headline"]) in html
    assistant = (await messages_of(app, conv))[-1]
    assert [part["type"] for part in assistant.parts] == ["text", "data-artifact"]
    assert assistant.parts[0]["text"] == "Tailored CV for Acme - AI Engineer is ready."
    assert assistant.parts[1]["data"] == {
        "id": str(artifact.id),
        "title": "CV · Acme - AI Engineer",
        "mime_type": "text/html",
    }


async def test_create_cv_short_edit_accepted(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    tailor_id = await seed_tailor(app, conv, uid)
    summary = sample_summary(40)

    run = await start_and_finish(
        app, client, conv, create_cv_input(str(tailor_id), summary, PROFILE.headline_options[0])
    )

    assert run.status == "succeeded"
    output = run.output
    assert output is not None
    assert output["summary"] == summary
    assert len(summary.split()) == 40
    async with app.state.sessionmaker() as session:
        artifact = (
            await session.execute(select(Artifact).where(Artifact.run_id == run.id))
        ).scalar_one()
    assert summary in app.state.artifact_storage.open(artifact.storage_key).decode("utf-8")


async def test_create_cv_edit_too_long_is_422_nothing_persisted(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    tailor_id = await seed_tailor(app, conv, uid)
    summary = sample_summary(95)

    r = await post_input(
        client, conv, create_cv_input(str(tailor_id), summary, PROFILE.headline_options[0])
    )

    assert r.status_code == 422
    errors = r.json()["errors"]
    assert ["body", "input", "summary"] in [error["loc"] for error in errors]
    assert any("summary" in str(error["msg"]) for error in errors)
    assert [run.id for run in await runs_of(app, conv)] == [tailor_id]
    assert await messages_of(app, conv) == []
    assert await balance(client) == 10


async def test_create_cv_unapproved_headline_is_422(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    tailor_id = await seed_tailor(app, conv, uid)

    r = await post_input(
        client,
        conv,
        create_cv_input(str(tailor_id), sample_summary(40), "Chief AI Visionary"),
    )

    assert r.status_code == 422
    locs = [error["loc"] for error in r.json()["errors"]]
    assert ["body", "input", "headline"] in locs
    assert [run.id for run in await runs_of(app, conv)] == [tailor_id]
    assert await messages_of(app, conv) == []
    assert await balance(client) == 10


async def test_create_cv_from_screening_source_is_422(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    source_id = await seed_screening(app, conv, uid)

    r = await post_input(
        client,
        conv,
        create_cv_input(str(source_id), sample_summary(40), PROFILE.headline_options[0]),
    )

    assert r.status_code == 422
    assert r.json()["code"] == "invalid_source_run"
    assert [run.id for run in await runs_of(app, conv)] == [source_id]
    assert await messages_of(app, conv) == []
    assert await balance(client) == 10


async def test_create_cv_download_filename(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    uid = await user_id(client)
    conv = await new_conversation(client)
    tailor_id = await seed_tailor(app, conv, uid)

    run = await start_and_finish(
        app,
        client,
        conv,
        create_cv_input(str(tailor_id), sample_summary(40), PROFILE.headline_options[0]),
    )

    assert run.status == "succeeded"
    today = datetime.now(UTC).date().isoformat()
    expected = f"cv-acme-ai-engineer-{today}.html"
    async with app.state.sessionmaker() as session:
        artifact = (
            await session.execute(select(Artifact).where(Artifact.run_id == run.id))
        ).scalar_one()
    assert artifact.filename == expected
    r = await client.get(f"/api/v1/artifacts/{artifact.id}/download")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="{expected}"'


SYNTHETIC = Path(__file__).resolve().parents[2] / "profiles" / "example.synthetic.yaml"


def private_profile_app(db_settings: Settings, tmp_path: Path) -> FastAPI:
    data: dict[str, Any] = cast(
        "dict[str, Any]", to_plain(load_yaml_text(SYNTHETIC.read_text(encoding="utf-8")))
    )
    data["metadata"]["synthetic"] = False
    data["identity"]["name"] = "Real Person"
    path = tmp_path / "real.private.yaml"
    path.write_text(json.dumps(data), encoding="utf-8")
    return create_app(db_settings.model_copy(update={"candidate_profile_path": str(path)}))


async def teardown_profile_app(application: FastAPI) -> None:
    await application.state.run_executor.shutdown()
    async with application.state.engine.begin() as conn:
        await conn.execute(delete(User))
    await application.state.engine.dispose()


async def test_create_cv_private_profile_regular_user_404(
    db_settings: Settings, tmp_path: Path
) -> None:
    application = private_profile_app(db_settings, tmp_path)
    try:
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", headers={"Origin": ORIGIN}
        ) as client:
            await register(client, "user@example.com")
            uid = await user_id(client)
            conv = await new_conversation(client)
            tailor_id = await seed_tailor(application, conv, uid)

            r = await post_input(
                client,
                conv,
                create_cv_input(str(tailor_id), sample_summary(40), PROFILE.headline_options[0]),
            )

            assert r.status_code == 404
            assert r.json()["code"] == "not_found"
            assert [run.id for run in await runs_of(application, conv)] == [tailor_id]
            assert await messages_of(application, conv) == []
            assert await balance(client) == 10
    finally:
        await teardown_profile_app(application)


async def test_create_cv_private_profile_admin_ok(db_settings: Settings, tmp_path: Path) -> None:
    application = private_profile_app(db_settings, tmp_path)
    try:
        transport = httpx.ASGITransport(app=application)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test", headers={"Origin": ORIGIN}
        ) as client:
            await register(client, "root@example.com")
            await set_role(application, "root@example.com", "admin")
            uid = await user_id(client)
            conv = await new_conversation(client)
            tailor_id = await seed_tailor(application, conv, uid)

            run = await start_and_finish(
                application,
                client,
                conv,
                create_cv_input(str(tailor_id), sample_summary(40), PROFILE.headline_options[0]),
            )

            assert run.status == "succeeded"
            async with application.state.sessionmaker() as session:
                artifact = (
                    await session.execute(select(Artifact).where(Artifact.run_id == run.id))
                ).scalar_one()
            html = application.state.artifact_storage.open(artifact.storage_key)
            assert b"Real Person" in html
            assert await balance(client) == 10
    finally:
        await teardown_profile_app(application)
