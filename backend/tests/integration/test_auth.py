import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import text

from app.api.deps import SESSION_COOKIE
from app.core.security import create_access_token
from tests.integration.conftest import PASSWORD, new_client

pytestmark = pytest.mark.integration

REGISTER = "/api/v1/auth/register"
LOGIN = "/api/v1/auth/login"
ME = "/api/v1/auth/me"
LOGOUT = "/api/v1/auth/logout"


async def register(client: httpx.AsyncClient, email: str = "ada@example.com") -> httpx.Response:
    return await client.post(REGISTER, json={"email": email, "password": PASSWORD})


async def test_register_success_sets_session_cookie(client: httpx.AsyncClient) -> None:
    r = await register(client, "Ada@Example.com")
    assert r.status_code == 201
    body = r.json()
    assert body["email"] == "ada@example.com"
    assert body["role"] == "user"
    assert "id" in body
    assert "password" not in r.text and "token" not in body
    cookie = r.headers["set-cookie"].lower()
    assert f"{SESSION_COOKIE}=" in cookie
    assert "httponly" in cookie and "samesite=lax" in cookie and "path=/" in cookie
    assert "secure" not in cookie  # AUTH_COOKIE_SECURE defaults to false


async def test_duplicate_email_any_case_is_409(client: httpx.AsyncClient, app: FastAPI) -> None:
    assert (await register(client, "ada@example.com")).status_code == 201
    r = await register(client, "ADA@EXAMPLE.COM")
    assert r.status_code == 409
    assert r.json()["code"] == "email_taken"
    async with app.state.engine.connect() as conn:
        count = (await conn.execute(text("SELECT count(*) FROM users"))).scalar_one()
    assert count == 1


async def test_weak_password_is_422(client: httpx.AsyncClient, app: FastAPI) -> None:
    r = await client.post(REGISTER, json={"email": "a@example.com", "password": "123456789"})
    assert r.status_code == 422
    async with app.state.engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM users"))).scalar_one() == 0


async def test_invalid_email_is_422(client: httpx.AsyncClient) -> None:
    r = await client.post(REGISTER, json={"email": "nope", "password": PASSWORD})
    assert r.status_code == 422


async def test_password_stored_as_argon2id(client: httpx.AsyncClient, app: FastAPI) -> None:
    await register(client)
    async with app.state.engine.connect() as conn:
        stored = (await conn.execute(text("SELECT password_hash FROM users"))).scalar_one()
    assert stored.startswith("$argon2id$")
    assert PASSWORD not in stored


async def test_login_valid_credentials(client: httpx.AsyncClient, app: FastAPI) -> None:
    await register(client)
    async with new_client(app) as other:
        r = await other.post(LOGIN, json={"email": "ADA@example.com", "password": PASSWORD})
        assert r.status_code == 200
        assert r.json()["email"] == "ada@example.com"
        assert SESSION_COOKIE in r.headers["set-cookie"]
        assert (await other.get(ME)).status_code == 200


async def test_login_wrong_password_and_unknown_email_identical(
    client: httpx.AsyncClient,
) -> None:
    await register(client)
    wrong = await client.post(LOGIN, json={"email": "ada@example.com", "password": "x" * 12})
    unknown = await client.post(LOGIN, json={"email": "who@example.com", "password": "x" * 12})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["code"] == unknown.json()["code"] == "invalid_credentials"
    assert wrong.json() == unknown.json()


async def test_login_deactivated_user(client: httpx.AsyncClient, app: FastAPI) -> None:
    await register(client)
    async with app.state.engine.begin() as conn:
        await conn.execute(text("UPDATE users SET is_active = false"))
    r = await client.post(LOGIN, json={"email": "ada@example.com", "password": PASSWORD})
    assert r.status_code == 401
    assert r.json()["code"] == "invalid_credentials"


async def test_me_authenticated_and_anonymous(client: httpx.AsyncClient, app: FastAPI) -> None:
    async with new_client(app) as anon:
        r = await anon.get(ME)
        assert r.status_code == 401
        assert r.json()["code"] == "not_authenticated"
    await register(client)
    r = await client.get(ME)
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"id", "email", "role", "credits"}


async def test_expired_token_is_401(client: httpx.AsyncClient, app: FastAPI) -> None:
    uid = uuid.uuid4()
    secret = app.state.settings.jwt_secret_key.get_secret_value()
    token = create_access_token(
        uid, 0, secret, ttl_minutes=1, now=datetime.now(UTC) - timedelta(hours=1)
    )
    client.cookies.set(SESSION_COOKIE, token)
    r = await client.get(ME)
    assert r.status_code == 401
    assert r.json()["code"] == "not_authenticated"


async def test_tampered_token_is_401(client: httpx.AsyncClient) -> None:
    await register(client)
    token = client.cookies[SESSION_COOKIE]
    client.cookies.set(SESSION_COOKIE, token[:-3] + ("abc" if token[-3:] != "abc" else "xyz"))
    r = await client.get(ME)
    assert r.status_code == 401


async def test_token_version_bump_invalidates_session(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    await register(client)
    async with app.state.engine.begin() as conn:
        await conn.execute(text("UPDATE users SET token_version = token_version + 1"))
    assert (await client.get(ME)).status_code == 401


async def test_deactivated_user_session_rejected(client: httpx.AsyncClient, app: FastAPI) -> None:
    await register(client)
    async with app.state.engine.begin() as conn:
        await conn.execute(text("UPDATE users SET is_active = false"))
    assert (await client.get(ME)).status_code == 401


async def test_logout_clears_cookie_with_or_without_session(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    async with new_client(app) as anon:
        r = await anon.post(LOGOUT)
        assert r.status_code == 204
    await register(client)
    r = await client.post(LOGOUT)
    assert r.status_code == 204
    set_cookie = r.headers["set-cookie"].lower()
    assert f"{SESSION_COOKIE}=" in set_cookie
    assert "max-age=0" in set_cookie or "expires=" in set_cookie
    assert (await client.get(ME)).status_code == 401


async def test_csrf_blocks_register_from_foreign_origin(
    client: httpx.AsyncClient, app: FastAPI
) -> None:
    r = await client.post(
        REGISTER,
        json={"email": "a@example.com", "password": PASSWORD},
        headers={"Origin": "https://evil.example"},
    )
    assert r.status_code == 403
    assert r.json()["code"] == "csrf_failed"
