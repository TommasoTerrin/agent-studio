from pathlib import Path

import httpx
import pytest

from app.agents.prospect.profile import ProfileError
from app.core.settings import Settings
from app.main import create_app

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
    for private in ("Northwind", "exp-1", "ach-1", "highlights", "evidence"):
        assert private not in text


def test_startup_fails_fast_on_missing_profile(settings: Settings, tmp_path: Path) -> None:
    bad = settings.model_copy(update={"candidate_profile_path": str(tmp_path / "missing.yaml")})
    with pytest.raises(ProfileError, match=r"missing.yaml"):
        create_app(bad)
