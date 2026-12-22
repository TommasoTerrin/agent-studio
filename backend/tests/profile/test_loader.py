import json
from pathlib import Path
from typing import Any

import pytest

from app.profile.loader import MAX_IMAGE_BYTES, ProfileError, load_profile


def _write(tmp_path: Path, data: dict[str, Any], name: str = "profile.yaml") -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_valid_profile_loads(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    assert load_profile(_write(tmp_path, profile_data)).identity.name.startswith("Alex")


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ProfileError, match="not found"):
        load_profile(tmp_path / "nope.yaml")


def test_invalid_yaml_does_not_echo_content(tmp_path: Path) -> None:
    path = tmp_path / "bad.yaml"
    path.write_text("secret_phone: [+1 555\n  key: : value", encoding="utf-8")
    with pytest.raises(ProfileError) as info:
        load_profile(path)
    message = str(info.value)
    assert "not valid YAML" in message
    assert "line " in message and ", column " in message
    assert "secret_phone" not in message
    assert "555" not in message


def test_not_a_mapping(tmp_path: Path) -> None:
    path = tmp_path / "list.yaml"
    path.write_text("- a\n- b\n", encoding="utf-8")
    with pytest.raises(ProfileError, match="mapping"):
        load_profile(path)


def test_schema_errors_use_dotted_locations(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    profile_data["education"][0]["date"] = "soon"
    with pytest.raises(ProfileError, match=r"education\.0\.date"):
        load_profile(_write(tmp_path, profile_data))


def test_photo_absolute_path_rejected(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    profile_data["identity"]["photo"] = str(tmp_path / "photo.png")
    with pytest.raises(ProfileError, match=r"identity\.photo.*relative"):
        load_profile(_write(tmp_path, profile_data))


@pytest.mark.parametrize("value", ["/etc/passwd", "\\windows\\x.png", "C:\\x.png"])
def test_rooted_paths_rejected(tmp_path: Path, profile_data: dict[str, Any], value: str) -> None:
    profile_data["identity"]["photo"] = value
    with pytest.raises(ProfileError, match=r"identity\.photo"):
        load_profile(_write(tmp_path, profile_data))


def test_photo_parent_traversal_rejected(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    profile_data["identity"]["photo"] = "../../etc/passwd"
    with pytest.raises(ProfileError, match=r"identity\.photo.*\.\."):
        load_profile(_write(tmp_path, profile_data))


def test_photo_outside_profile_dir_via_symlink_rejected(
    tmp_path: Path, profile_data: dict[str, Any]
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.png").write_bytes(b"x")
    inside = tmp_path / "inside"
    inside.mkdir()
    try:
        (inside / "link.png").symlink_to(outside / "secret.png")
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available")
    profile_data["identity"]["photo"] = "link.png"
    with pytest.raises(ProfileError, match=r"identity\.photo.*inside"):
        load_profile(_write(inside, profile_data))


def test_missing_badge_named(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    profile_data["education"][0]["badge"] = "badge.png"
    with pytest.raises(ProfileError, match=r"education\.0\.badge.*not found"):
        load_profile(_write(tmp_path, profile_data))


def test_unsupported_image_suffix_rejected(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    (tmp_path / "photo.gif").write_bytes(b"GIF89a")
    profile_data["identity"]["photo"] = "photo.gif"
    with pytest.raises(ProfileError, match=r"identity\.photo.*\.png"):
        load_profile(_write(tmp_path, profile_data))


def test_oversized_image_rejected(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    (tmp_path / "photo.png").write_bytes(b"\0" * (MAX_IMAGE_BYTES + 1))
    profile_data["identity"]["photo"] = "photo.png"
    with pytest.raises(ProfileError, match=r"identity\.photo.*larger than 10 MB"):
        load_profile(_write(tmp_path, profile_data))


def test_valid_relative_photo_accepted(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    (tmp_path / "photo.png").write_bytes(b"\0")
    profile_data["identity"]["photo"] = "photo.png"
    assert load_profile(_write(tmp_path, profile_data)).identity.photo == "photo.png"
