"""Shared helpers for integration tests."""

import httpx
from fastapi import FastAPI
from sqlalchemy import update

from app.models.user import User
from tests.integration.conftest import PASSWORD


async def register(client: httpx.AsyncClient, email: str = "ada@example.com") -> httpx.Response:
    return await client.post("/api/v1/auth/register", json={"email": email, "password": PASSWORD})


async def set_role(app: FastAPI, email: str, role: str) -> None:
    async with app.state.engine.begin() as conn:
        await conn.execute(update(User).where(User.email == email).values(role=role))


async def assert_owned_resource_is_404(
    owner: httpx.AsyncClient, other: httpx.AsyncClient, url: str
) -> None:
    """Ownership rule: the owner sees the resource, anyone else gets an indistinguishable 404."""
    assert (await owner.get(url)).status_code == 200
    foreign = await other.get(url)
    missing = await other.get(url.rsplit("/", 1)[0] + "/00000000-0000-0000-0000-000000000000")
    assert foreign.status_code == 404
    assert foreign.json()["code"] == missing.json()["code"] == "not_found"
