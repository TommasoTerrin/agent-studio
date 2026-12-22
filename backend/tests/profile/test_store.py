"""Tests for the live profile store (`app.profile.store`)."""

import json
from dataclasses import FrozenInstanceError
from pathlib import Path
from typing import Any

import pytest

from app.profile.loader import ProfileError
from app.profile.store import LoadedProfile, ProfileStore, file_version


def _write(path: Path, data: dict[str, Any]) -> None:
    path.write_text(json.dumps(data), encoding="utf-8")


def _store(tmp_path: Path, profile_data: dict[str, Any]) -> ProfileStore:
    path = tmp_path / "profile.yaml"
    _write(path, profile_data)
    return ProfileStore.load(path)


def test_version_changes_with_any_byte() -> None:
    assert file_version(b"a: 1\n") == file_version(b"a: 1\n")
    assert len(file_version(b"a: 1\n")) == 12
    assert file_version(b"a: 1\n") != file_version(b"a: 2\n")
    assert file_version(b"a: 1\n") != file_version(b"a: 1\n\n")


def test_load_builds_a_complete_snapshot(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    store = _store(tmp_path, profile_data)
    snapshot = store.current
    assert isinstance(snapshot, LoadedProfile)
    assert snapshot.path == tmp_path / "profile.yaml"
    assert snapshot.version == file_version((tmp_path / "profile.yaml").read_bytes())
    assert "exp-1" in snapshot.evidence_index
    assert snapshot.cv_assets.photo is None


def test_missing_file_raises_profile_error(tmp_path: Path) -> None:
    with pytest.raises(ProfileError):
        ProfileStore.load(tmp_path / "nope.yaml")


def test_reload_swaps_atomically(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    store = _store(tmp_path, profile_data)
    before = store.current
    profile_data["summary"] = "A different summary of the fictional candidate."
    _write(tmp_path / "profile.yaml", profile_data)
    after = store.reload()
    assert store.current is after
    assert after is not before
    assert after.version != before.version
    assert after.profile.summary.startswith("A different summary")
    assert before.profile.summary == "A short summary of the fictional candidate."


def test_failed_reload_keeps_previous(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    store = _store(tmp_path, profile_data)
    before = store.current
    (tmp_path / "profile.yaml").write_text("summary: [unclosed\n  key: : value", encoding="utf-8")
    with pytest.raises(ProfileError):
        store.reload()
    assert store.current is before
    assert store.current.version == before.version


def test_failed_reload_of_invalid_schema_keeps_previous(
    tmp_path: Path, profile_data: dict[str, Any]
) -> None:
    store = _store(tmp_path, profile_data)
    before = store.current
    profile_data["identity"]["headline"] = "Not one of the options"
    _write(tmp_path / "profile.yaml", profile_data)
    with pytest.raises(ProfileError):
        store.reload()
    assert store.current is before


def test_snapshot_is_immutable(tmp_path: Path, profile_data: dict[str, Any]) -> None:
    snapshot = _store(tmp_path, profile_data).current
    field = "version"
    with pytest.raises(FrozenInstanceError):
        setattr(snapshot, field, "000000000000")
    extra = "extra"
    with pytest.raises(FrozenInstanceError):
        setattr(snapshot, extra, 1)
    assert snapshot.version != "000000000000"


def test_register_swaps_without_reading_the_file(
    tmp_path: Path, profile_data: dict[str, Any]
) -> None:
    store = _store(tmp_path, profile_data)
    before = store.current
    (tmp_path / "profile.yaml").write_text("not: a profile\n", encoding="utf-8")
    replacement = LoadedProfile(
        profile=before.profile,
        evidence_index=before.evidence_index,
        cv_assets=before.cv_assets,
        version="abc123abc123",
        path=before.path,
    )
    store.register(replacement)
    assert store.current is replacement
    assert store.current.version == "abc123abc123"
