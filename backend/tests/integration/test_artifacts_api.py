import hashlib
import uuid

import httpx
import pytest
from fastapi import FastAPI

from app.modules.artifacts.service import ArtifactService, artifact_filename
from tests.integration.conftest import new_client
from tests.integration.helpers import assert_owned_resource_is_404, make_run, register

pytestmark = pytest.mark.integration

HTML = "<!doctype html><html lang='en'><body>ciao à</body></html>".encode()


async def make_artifact(
    app: FastAPI, client: httpx.AsyncClient, filename: str = "prospect-x.html"
) -> uuid.UUID:
    uid = uuid.UUID((await client.get("/api/v1/auth/me")).json()["id"])
    run_id = await make_run(app, uid)
    async with app.state.sessionmaker() as session:
        artifact = await ArtifactService(session, app.state.artifact_storage).create(
            user_id=uid,
            run_id=run_id,
            data=HTML,
            mime_type="text/html",
            title="Prospect - AI Engineer at Acme",
            filename=filename,
        )
        await session.commit()
        return artifact.id


@pytest.mark.parametrize(
    ("role", "company", "expected"),
    [
        ("AI Engineer", "Acme / Labs", "prospect-ai-engineer-acme-labs.html"),
        ("Ingegnere dell'IA", "Società È", "prospect-ingegnere-dell-ia-societa-e.html"),
        ("../../etc", "passwd" + chr(92) + "x", "prospect-etc-passwd-x.html"),
        ("日本語", "会社", "prospect-document.html"),
        ("a" * 200, "b" * 200, "prospect-" + "a" * 40 + "-" + "b" * 40 + ".html"),
    ],
)
def test_artifact_filename_is_safe_ascii(role: str, company: str, expected: str) -> None:
    name = artifact_filename(role, company)
    assert name == expected
    assert name.isascii()
    assert "/" not in name
    assert "\\" not in name


async def test_metadata_for_owner_and_404_for_others(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client, "a@example.com")
    artifact_id = await make_artifact(app, client)
    url = f"/api/v1/artifacts/{artifact_id}"
    data = (await client.get(url)).json()
    assert data["id"] == str(artifact_id)
    assert data["mime_type"] == "text/html"
    assert data["size_bytes"] == len(HTML)
    assert data["title"] == "Prospect - AI Engineer at Acme"
    assert {"run_id", "created_at"} <= data.keys()
    assert "storage_key" not in data
    async with new_client(app) as other:
        await register(other, "b@example.com")
        await assert_owned_resource_is_404(client, other, url)
        for suffix in ("content", "download"):
            assert (await other.get(f"{url}/{suffix}")).status_code == 404


async def test_content_headers(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    artifact_id = await make_artifact(app, client)
    r = await client.get(f"/api/v1/artifacts/{artifact_id}/content")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/html")
    csp = r.headers["content-security-policy"]
    for directive in (
        "default-src 'none'",
        "script-src 'none'",
        "frame-ancestors 'self'",
        "form-action 'none'",
        "base-uri 'none'",
        "object-src 'none'",
        "connect-src 'none'",
    ):
        assert directive in csp
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "private, no-store"
    assert "attachment" not in r.headers.get("content-disposition", "")
    assert r.content == HTML


async def test_download_is_an_attachment_with_the_stored_bytes(
    app: FastAPI, client: httpx.AsyncClient
) -> None:
    await register(client)
    artifact_id = await make_artifact(app, client, "prospect-ai-engineer-acme-labs.html")
    r = await client.get(f"/api/v1/artifacts/{artifact_id}/download")
    assert r.status_code == 200
    assert (
        r.headers["content-disposition"]
        == 'attachment; filename="prospect-ai-engineer-acme-labs.html"'
    )
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.content == HTML
    assert (
        hashlib.sha256(r.content).hexdigest()
        == (await client.get(f"/api/v1/artifacts/{artifact_id}")).json()["sha256"]
    )


async def test_requires_authentication(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    artifact_id = await make_artifact(app, client)
    async with new_client(app) as anon:
        for suffix in ("", "/content", "/download"):
            assert (await anon.get(f"/api/v1/artifacts/{artifact_id}{suffix}")).status_code == 401


async def test_missing_file_is_404_not_500(app: FastAPI, client: httpx.AsyncClient) -> None:
    await register(client)
    artifact_id = await make_artifact(app, client)
    storage = app.state.artifact_storage
    for path in storage._root.rglob("*.html"):  # pyright: ignore[reportPrivateUsage]
        path.unlink()
    assert (await client.get(f"/api/v1/artifacts/{artifact_id}/content")).status_code == 404
