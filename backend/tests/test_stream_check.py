import json

import httpx
import pytest

from app.api.v1 import system
from app.core.settings import Settings
from app.main import create_app

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def fast_stream(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(system, "STREAM_INTERVAL_SECONDS", 0.01)


async def get(settings: Settings, url: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.get(url)


async def test_stream_check_emits_five_numbered_events(settings: Settings) -> None:
    r = await get(settings, "/api/v1/system/stream-check")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/event-stream")
    assert r.headers["cache-control"] == "no-cache"
    assert r.headers["x-accel-buffering"] == "no"
    data = [line[len("data: ") :] for line in r.text.splitlines() if line.startswith("data: ")]
    assert [json.loads(d)["n"] for d in data if d != "{}"] == [1, 2, 3, 4, 5]
    assert r.text.rstrip().endswith("event: done\ndata: {}")


async def test_stream_check_is_absent_in_production() -> None:
    prod = Settings(  # pyright: ignore[reportCallIssue]
        _env_file=None,  # pyright: ignore[reportCallIssue]
        environment="production",
        agent_model="openai-compatible:openai/gpt-4o-mini",
        jwt_secret_key="x",  # pyright: ignore[reportArgumentType]
        postgres_password="x",  # pyright: ignore[reportArgumentType]
    )
    r = await get(prod, "/api/v1/system/stream-check")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "not_found"
