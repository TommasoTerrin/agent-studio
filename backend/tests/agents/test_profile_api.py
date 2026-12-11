from pathlib import Path

import httpx
import pytest

from app.core.settings import Settings
from app.main import create_app
from app.profile import ProfileError

pytestmark = pytest.mark.unit


async def test_public_profile_exposes_only_the_card(settings: Settings) -> None:
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/profile/public")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"name", "headline", "location", "links", "synthetic"}
    assert body["synthetic"] is True
    assert "synthetic" in body["name"].lower()
    text = response.text
    for private in ("Northwind", "exp-1", "exp-2.d1", "highlights", "evidence"):
        assert private not in text


async def test_public_profile_has_no_phone_or_email(settings: Settings) -> None:
    app = create_app(settings)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/profile/public")
    assert "+1 555 0100" not in response.text
    assert "alex@example.com" not in response.text
    assert "@" not in response.text


def test_startup_fails_fast_on_missing_profile(settings: Settings, tmp_path: Path) -> None:
    bad = settings.model_copy(update={"candidate_profile_path": str(tmp_path / "missing.yaml")})
    with pytest.raises(ProfileError, match=r"missing.yaml"):
        create_app(bad)
