import logging

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel

from app.core.errors import AppError, NotFoundError
from app.core.settings import Settings
from app.main import create_app

pytestmark = pytest.mark.unit


class Payload(BaseModel):
    count: int


def build(settings: Settings) -> FastAPI:
    app = create_app(settings)

    @app.get("/api/v1/_t/app-error")
    async def app_error() -> None:  # pyright: ignore[reportUnusedFunction]
        raise NotFoundError("thing_not_found", "Thing not found", "No such thing.")

    @app.get("/api/v1/_t/boom")
    async def boom() -> None:  # pyright: ignore[reportUnusedFunction]
        raise RuntimeError("secret internal detail /srv/app/x.py")

    @app.post("/api/v1/_t/validate")
    async def validate(payload: Payload) -> Payload:  # pyright: ignore[reportUnusedFunction]
        return payload

    return app


async def request(app: FastAPI, method: str, url: str, **kw: object) -> httpx.Response:
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        return await client.request(method, url, **kw)  # pyright: ignore[reportArgumentType]


async def test_app_error_is_problem_json(settings: Settings) -> None:
    r = await request(build(settings), "GET", "/api/v1/_t/app-error")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "thing_not_found"
    assert body["status"] == 404
    assert body["title"] == "Thing not found"
    assert body["detail"] == "No such thing."
    assert "type" in body


async def test_unknown_route_is_404_problem(settings: Settings) -> None:
    r = await request(build(settings), "GET", "/api/v1/does-not-exist")
    assert r.status_code == 404
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "not_found"


async def test_trailing_slash_is_404_not_redirect(settings: Settings) -> None:
    r = await request(build(settings), "GET", "/api/v1/health/live/")
    assert r.status_code == 404
    assert "location" not in r.headers


async def test_validation_error_is_422_without_echoing_input(settings: Settings) -> None:
    r = await request(
        build(settings),
        "POST",
        "/api/v1/_t/validate",
        json={"count": "super-secret"},
        headers={"Origin": settings.app_base_url},
    )
    assert r.status_code == 422
    assert r.headers["content-type"].startswith("application/problem+json")
    body = r.json()
    assert body["code"] == "validation_error"
    assert body["errors"][0]["loc"] == ["body", "count"]
    assert "super-secret" not in r.text


async def test_unhandled_exception_is_generic_500_and_logged(
    settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.ERROR):
        r = await request(build(settings), "GET", "/api/v1/_t/boom")
    assert r.status_code == 500
    assert r.headers["content-type"].startswith("application/problem+json")
    assert r.json()["code"] == "internal_error"
    assert "secret internal detail" not in r.text
    assert "Traceback" not in r.text
    logged = [rec for rec in caplog.records if rec.exc_info and rec.levelno >= logging.ERROR]
    assert logged, "exception must be logged server-side"


def test_app_error_defaults() -> None:
    err = AppError("c", 418, "t")
    assert (err.code, err.status, err.title, err.detail) == ("c", 418, "t", None)
