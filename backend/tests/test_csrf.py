import httpx
import pytest

from app.core.settings import Settings
from app.main import create_app

ORIGIN = "http://localhost:3000"


@pytest.fixture
async def client(settings: Settings):
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


URL = "/api/v1/_csrf_probe"  # unknown path: a 404 problem means the middleware let it through


async def test_foreign_origin_rejected(client: httpx.AsyncClient) -> None:
    r = await client.post(URL, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failed"


async def test_missing_origin_and_referer_rejected(client: httpx.AsyncClient) -> None:
    r = await client.post(URL)
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failed"


async def test_allowed_origin_passes(client: httpx.AsyncClient) -> None:
    r = await client.post(URL, headers={"Origin": ORIGIN})
    assert r.json().get("code") != "csrf_failed"


async def test_referer_fallback(client: httpx.AsyncClient) -> None:
    ok = await client.post(URL, headers={"Referer": f"{ORIGIN}/sign-in"})
    assert ok.json().get("code") != "csrf_failed"
    bad = await client.post(URL, headers={"Referer": "https://evil.example/x"})
    assert bad.status_code == 403


async def test_origin_with_lookalike_host_rejected(client: httpx.AsyncClient) -> None:
    r = await client.post(URL, headers={"Origin": "http://localhost:3000.evil.example"})
    assert r.status_code == 403


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
async def test_all_unsafe_methods_checked(client: httpx.AsyncClient, method: str) -> None:
    r = await client.request(method, URL, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


async def test_safe_methods_not_checked(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/health/live", headers={"Origin": "https://evil.example"})
    assert r.status_code == 200
