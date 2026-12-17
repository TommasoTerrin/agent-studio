import json
import re
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from pydantic_ai.exceptions import ModelHTTPError
from sqlalchemy import select

from app.models.chat import Artifact
from tests.integration.helpers import register
from tests.integration.model_helpers import failing_model, use_model
from tests.integration.runs_helpers import (
    INPUT,
    balance,
    messages_of,
    new_conversation,
    post_input,
    runs_of,
)

pytestmark = pytest.mark.integration


def chunks_of(response: httpx.Response) -> list[dict[str, Any]]:
    frames = [f for f in response.text.split("\n\n") if f]
    assert frames[-1] == "data: [DONE]"
    assert all(f.startswith("data: ") for f in frames)
    return [json.loads(f.removeprefix("data: ")) for f in frames[:-1]]


async def test_stream_of_a_successful_run(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await new_conversation(client)
    r = await post_input(client, conv)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["x-vercel-ai-ui-message-stream"] == "v1"
    assert "no-cache" in r.headers["cache-control"]
    assert r.headers["x-accel-buffering"] == "no"
    chunks = chunks_of(r)
    types = [c["type"] for c in chunks]
    assert types[0] == "start"
    assert chunks[0]["messageId"]
    assert types[-2:] == ["finish-step", "finish"]
    assert types.count("text-start") == 1
    assert types.count("text-delta") >= 1
    assert types.index("text-end") < types.index("data-artifact")
    statuses = [c["data"]["status"] for c in chunks if c["type"] == "data-run"]
    assert statuses == ["running", "rendering", "succeeded"]
    run_ids = {c["data"]["run_id"] for c in chunks if c["type"] == "data-run"}
    assert len(run_ids) == 1
    screening = next(c for c in chunks if c["type"] == "data-screening")["data"]
    artifact = next(c for c in chunks if c["type"] == "data-artifact")["data"]
    streamed_text = "".join(c["delta"] for c in chunks if c["type"] == "text-delta")
    # The stream and the stored assistant message carry the same text and artifact part.
    _, assistant = await messages_of(app, conv)
    assert assistant.parts == [
        {"type": "text", "text": streamed_text},
        {"type": "data-screening", "data": screening},
        {"type": "data-artifact", "data": artifact},
    ]
    assert str(assistant.run_id) in run_ids
    meta = await client.get(f"/api/v1/artifacts/{artifact['id']}")
    assert meta.status_code == 200


async def test_stream_of_a_failed_run_reports_the_refund(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, failing_model(text='{"nope": true}'))
    await register(client)
    conv = await new_conversation(client)
    chunks = chunks_of(await post_input(client, conv))
    types = [c["type"] for c in chunks]
    assert types[-3:] == ["error", "finish-step", "finish"]
    error = chunks[-3]["errorText"]
    assert "agent_output_invalid" in error
    assert "refunded" in error
    assert [c["data"]["status"] for c in chunks if c["type"] == "data-run"][-1] == "failed"
    assert "data-artifact" not in types
    assert (await client.get("/api/v1/credits")).json()["balance"] == 10


async def test_rejected_submissions_are_not_streams(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    use_model(monkeypatch, failing_model(lambda: ModelHTTPError(500, "claude")))
    await register(client)
    r = await client.post(
        f"/api/v1/conversations/{await new_conversation(client)}/messages", json={"input": {}}
    )
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")


async def test_screening_streams_one_delta_per_posting(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await new_conversation(client)
    base = INPUT["postings"][0]
    three = {
        **INPUT,
        "postings": [{**base, "label": f"Role {index}"} for index in range(1, 4)],
    }
    chunks = chunks_of(await post_input(client, conv, three))
    deltas = [chunk["delta"] for chunk in chunks if chunk["type"] == "text-delta"]
    analysed = [delta for delta in deltas if delta.startswith("Analysed ")]
    assert len(analysed) == 3
    assert all(re.fullmatch(r"Analysed Role \d: \d+/100", delta.rstrip("\n")) for delta in analysed)
    assert all(delta.endswith("\n") for delta in analysed)
    streamed = "".join(deltas)
    _, assistant = await messages_of(app, conv)
    text_part = next(part for part in assistant.parts if part["type"] == "text")
    assert text_part["text"] == streamed


async def test_screening_stream_has_screening_part(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    conv = await new_conversation(client)
    chunks = chunks_of(await post_input(client, conv))
    types = [c["type"] for c in chunks]
    assert types.index("text-end") < types.index("data-screening") < types.index("data-artifact")
    screening = next(c for c in chunks if c["type"] == "data-screening")["data"]
    (run,) = await runs_of(app, conv)
    assert screening == {
        "run_id": str(run.id),
        "postings": [{"index": 1, "name": "Acme - AI Engineer", "score": 100, "rank": 1}],
    }
    _, assistant = await messages_of(app, conv)
    assert assistant.parts[1] == {"type": "data-screening", "data": screening}


async def test_tailor_stream_has_proposal_part_and_no_artifact(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    conv = await new_conversation(client)
    first = await post_input(client, conv)
    assert first.status_code == 200
    await app.state.run_executor.wait_idle()
    screening_run = (await runs_of(app, conv))[0]
    tailor_input = {"kind": "tailor", "source_run_id": str(screening_run.id), "posting_index": 1}

    r = await post_input(client, conv, tailor_input)

    assert r.status_code == 200
    chunks = chunks_of(r)
    types = [c["type"] for c in chunks]
    assert "data-artifact" not in types
    assert types.index("text-end") < types.index("data-summary-proposal")
    assert [c["data"]["status"] for c in chunks if c["type"] == "data-run"] == [
        "running",
        "succeeded",
    ]
    proposal = next(c for c in chunks if c["type"] == "data-summary-proposal")["data"]
    await app.state.run_executor.wait_idle()
    runs = await runs_of(app, conv)
    (tailor_run,) = [run for run in runs if run.id != screening_run.id]
    assert tailor_run.status == "succeeded"
    assert proposal["run_id"] == str(tailor_run.id)
    assert proposal["source_run_id"] == str(screening_run.id)
    assert proposal["posting_index"] == 1
    assert proposal["sentences"]
    streamed_text = "".join(c["delta"] for c in chunks if c["type"] == "text-delta")
    assistant = (await messages_of(app, conv))[-1]
    assert assistant.parts == [
        {"type": "text", "text": streamed_text},
        {"type": "data-summary-proposal", "data": proposal},
    ]
    async with app.state.sessionmaker() as session:
        artifacts = (
            (await session.execute(select(Artifact).where(Artifact.run_id == tailor_run.id)))
            .scalars()
            .all()
        )
    assert artifacts == []
    assert await balance(client) == 8  # screening 1 + tailor 1
