import asyncio
import json

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.models.chat import Artifact
from tests.integration.helpers import register
from tests.integration.model_helpers import gated_success_model, use_model
from tests.integration.runs_helpers import balance, messages_of, new_conversation, runs_of
from tests.integration.stream_helpers import open_stream

pytestmark = pytest.mark.integration


async def test_http_client_disconnect_mid_stream_does_not_stop_the_run(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()
    use_model(monkeypatch, gated_success_model(gate))
    await register(client)
    conv = await new_conversation(client)

    stream = await open_stream(app, client, conv)
    assert stream.status == 200
    assert stream.headers["x-vercel-ai-ui-message-stream"] == "v1"
    first = await stream.next_frame()
    assert first is not None
    assert json.loads(first.removeprefix("data: "))["type"] == "start"
    (run,) = await runs_of(app, conv)
    assert run.status == "running"  # mid-run: the model is still gated

    await stream.disconnect()  # the browser tab is closed
    gate.set()  # the model finishes after the client left
    await app.state.run_executor.wait_idle()

    (run,) = await runs_of(app, conv)
    assert run.status == "succeeded"
    async with app.state.sessionmaker() as session:
        artifacts = (await session.execute(select(Artifact).where(Artifact.run_id == run.id))).all()
    assert len(artifacts) == 1
    assert await balance(client) == 9
    assert [m.role for m in await messages_of(app, conv)] == ["user", "assistant"]
    detail = (await client.get(f"/api/v1/conversations/{conv}")).json()
    assert [p["type"] for p in detail["messages"][1]["parts"]] == [
        "text",
        "data-screening",
        "data-artifact",
    ]


async def test_subscriber_cancelled_mid_run_does_not_stop_the_run(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()
    use_model(monkeypatch, gated_success_model(gate))
    await register(client)
    conv = await new_conversation(client)
    stream = await open_stream(app, client, conv)
    (run,) = await runs_of(app, conv)
    channel = app.state.run_executor.channel(run.id)
    assert channel is not None

    received = asyncio.Event()

    async def consume() -> None:
        async for _event in channel.subscribe(idle_timeout=0.1):
            received.set()

    consumer = asyncio.create_task(consume())
    await received.wait()  # the subscriber is attached and has received something
    assert not channel.closed  # still mid-run (the model is gated)
    consumer.cancel()  # the subscriber goes away
    with pytest.raises(asyncio.CancelledError):
        await consumer
    gate.set()
    await stream.read_all()
    await app.state.run_executor.wait_idle()
    (run,) = await runs_of(app, conv)
    assert run.status == "succeeded"
    assert await balance(client) == 9


async def test_late_subscriber_replays_the_events_from_the_start(
    app: FastAPI, client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    gate = asyncio.Event()
    use_model(monkeypatch, gated_success_model(gate))
    await register(client)
    conv = await new_conversation(client)
    stream = await open_stream(app, client, conv)
    (run,) = await runs_of(app, conv)
    channel = app.state.run_executor.channel(run.id)
    assert channel is not None
    gate.set()
    await stream.read_all()
    await app.state.run_executor.wait_idle()
    events = [e async for e in channel.subscribe() if e is not None]
    assert events[0].type == "status"
    assert events[0].data == {"status": "running"}
    assert events[-1].type == "artifact"
