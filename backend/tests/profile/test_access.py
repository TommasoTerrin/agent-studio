"""Tests for the editability rules (`app.profile.editing.access`)."""

from pathlib import Path
from typing import Any

import pytest

from app.profile.editing import access
from app.profile.editing.access import AccessReason, Editable, ReadOnly, profile_access
from app.profile.loader import load_profile
from app.profile.yaml_io import dump_yaml


def _private_data(profile_data: dict[str, Any], **metadata: Any) -> dict[str, Any]:
    return {**profile_data, "metadata": {"synthetic": False, "public": False, **metadata}}


def _public_data(profile_data: dict[str, Any]) -> dict[str, Any]:
    contacts = {**profile_data["identity"]["contacts"], "phone": None, "email": None}
    contacts["location"] = None
    return {
        **profile_data,
        "metadata": {"public": True},
        "identity": {**profile_data["identity"], "contacts": contacts},
    }


def _block_yaml(data: dict[str, Any]) -> str:
    """Block-style YAML (not JSON: flow mappings count as unsupported)."""
    return dump_yaml(data)


def _write(path: Path, data: dict[str, Any]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_block_yaml(data), encoding="utf-8")
    return path


def _private_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "profiles" / "private"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _reason(result: Editable | ReadOnly) -> AccessReason:
    assert isinstance(result, ReadOnly), f"expected read-only, got {result}"
    return result.reason


def test_private_copy_is_editable(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    path = _write(_private_dir(tmp_path) / "me.private.yaml", _private_data(profile_data))
    assert profile_access(load_profile(path), path) == Editable()


def test_synthetic_profile_is_read_only(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    data = {**profile_data, "metadata": {"synthetic": True}}
    path = _write(_private_dir(tmp_path) / "synthetic.private.yaml", data)
    assert _reason(profile_access(load_profile(path), path)) == "synthetic"


def test_public_profile_is_read_only(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    path = _write(_private_dir(tmp_path) / "me.public.yaml", _public_data(profile_data))
    assert _reason(profile_access(load_profile(path), path)) == "public"


def test_outside_private_is_read_only(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    path = _write(tmp_path / "profiles" / "me.yaml", _private_data(profile_data))
    assert _reason(profile_access(load_profile(path), path)) == "outside_private"


def test_folder_named_private_not_under_profiles_is_outside(
    tmp_path: Path, profile_data: dict[str, Any]
) -> None:
    path = _write(tmp_path / "elsewhere" / "private" / "me.yaml", _private_data(profile_data))
    assert _reason(profile_access(load_profile(path), path)) == "outside_private"


def test_symlink_out_of_private_is_rejected(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    outside = _write(tmp_path / "outside.yaml", _private_data(profile_data))
    link = _private_dir(tmp_path) / "link.yaml"
    try:
        link.symlink_to(outside)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this machine")
    # The link resolves outside the private folder, so it is refused.
    assert _reason(profile_access(load_profile(outside), link)) == "outside_private"


def test_dotdot_escape_is_rejected(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    data = _private_data(profile_data)
    _private_dir(tmp_path)
    parent = _write(tmp_path / "profiles" / "escape.yaml", data)
    sneaky = tmp_path / "profiles" / "private" / ".." / "escape.yaml"
    assert _reason(profile_access(load_profile(parent), sneaky)) == "outside_private"


def test_anchor_makes_it_unsupported(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    data = _private_data(profile_data)
    body = _block_yaml({key: value for key, value in data.items() if key != "metadata"})
    anchored = _private_dir(tmp_path) / "anchored.yaml"
    anchored.write_text(
        "metadata: &meta\n  version: 2\n  synthetic: false\n  public: false\n" + body,
        encoding="utf-8",
    )
    control = _write(_private_dir(tmp_path) / "control.yaml", data)
    assert _reason(profile_access(load_profile(control), anchored)) == "unsupported_yaml"


def test_several_documents_make_it_unsupported(
    tmp_path: Path, profile_data: dict[str, Any]
) -> None:
    data = _private_data(profile_data)
    multi = _private_dir(tmp_path) / "multi.yaml"
    multi.write_text(f"---\n{_block_yaml(data)}---\nother: 1\n", encoding="utf-8")
    control = _write(_private_dir(tmp_path) / "control.yaml", data)
    assert _reason(profile_access(load_profile(control), multi)) == "unsupported_yaml"


def test_not_writable_directory(
    tmp_path: Path, profile_data: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _write(_private_dir(tmp_path) / "me.private.yaml", _private_data(profile_data))
    profile = load_profile(path)

    def deny_write(_target: object, _mode: int) -> bool:
        return False

    monkeypatch.setattr(access.os, "access", deny_write)
    assert _reason(profile_access(profile, path)) == "not_writable"


def test_reason_priority(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    # Synthetic and public win over the path: outside private/ they still report the flag.
    synthetic = _write(
        tmp_path / "synthetic.yaml", {**profile_data, "metadata": {"synthetic": True}}
    )
    assert _reason(profile_access(load_profile(synthetic), synthetic)) == "synthetic"

    public = _write(tmp_path / "public.yaml", _public_data(profile_data))
    assert _reason(profile_access(load_profile(public), public)) == "public"
