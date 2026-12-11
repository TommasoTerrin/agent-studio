import base64
import io
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from app.profile import Profile
from app.profile.cv import prepare_cv_assets
from app.profile.loader import ProfileError


def _png(path: Path, size: tuple[int, int] = (40, 60)) -> None:
    Image.new("RGBA", size, (10, 20, 30, 255)).save(path)


def test_prepare_assets_without_photo(profile_data: dict[str, Any], tmp_path: Path) -> None:
    assets = prepare_cv_assets(Profile.model_validate(profile_data), tmp_path)
    assert assets.photo is None
    assert assets.badges == {}


def test_prepare_assets_with_photo_and_badge(profile_data: dict[str, Any], tmp_path: Path) -> None:
    _png(tmp_path / "me.png")
    _png(tmp_path / "uni.png")
    profile_data["identity"]["photo"] = "me.png"
    profile_data["education"][0]["badge"] = "uni.png"
    assets = prepare_cv_assets(Profile.model_validate(profile_data), tmp_path)
    assert assets.photo is not None
    assert assets.photo.startswith("data:image/webp;base64,")
    assert set(assets.badges) == {0}
    decoded = Image.open(io.BytesIO(base64.b64decode(assets.badges[0].split(",", 1)[1])))
    assert decoded.size == (40, 60)


def test_unreadable_image_raises_profile_error(
    profile_data: dict[str, Any], tmp_path: Path
) -> None:
    (tmp_path / "me.png").write_text("not an image", encoding="utf-8")
    profile_data["identity"]["photo"] = "me.png"
    with pytest.raises(ProfileError):
        prepare_cv_assets(Profile.model_validate(profile_data), tmp_path)
