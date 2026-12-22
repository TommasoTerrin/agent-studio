"""Tests for the atomic profile save, conflicts and history (`app.profile.editing.writer`)."""

import asyncio
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.profile.editing import writer as writer_module
from app.profile.editing.history import History, UnknownSnapshot
from app.profile.editing.models import EditableProfile, Prepared, prepare_edit
from app.profile.editing.writer import ProfileConflict, ProfileWriteError, ProfileWriter
from app.profile.loader import load_profile
from app.profile.store import ProfileStore, file_version
from app.profile.yaml_io import dump_yaml, load_yaml_text

REPO_ROOT = Path(__file__).resolve().parents[3]


def _bytes(path: Path) -> bytes:
    return path.read_bytes()


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _write(path: Path, data: bytes) -> None:
    path.write_bytes(data)


@pytest.fixture
def profile_path(tmp_path: Path, profile_data: dict[str, Any]) -> Path:
    profile_data["metadata"] = {"synthetic": False, "public": False, "version": 2}
    path = tmp_path / "candidate.private.yaml"
    _write(path, dump_yaml(profile_data).encode("utf-8"))
    return path


def _prepared(profile_path: Path, **changes: Any) -> tuple[Prepared, str]:
    """A prepared edit of the profile on disk, and the version it started from."""
    store = ProfileStore.load(profile_path)
    draft: dict[str, Any] = EditableProfile.from_profile(store.current.profile).model_dump()
    draft.update(changes)
    prepared = prepare_edit(
        load_yaml_text(_text(profile_path)),
        store.current.profile,
        EditableProfile.model_validate(draft),
    )
    return prepared, store.current.version


async def test_save_writes_snapshot_then_new_file(profile_path: Path) -> None:
    original = _bytes(profile_path)
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    base_version = store.current.version
    prepared, _ = _prepared(profile_path, summary="The rewritten summary of the candidate.")

    version = await writer.save(prepared, base_version)

    assert version != base_version
    assert version == store.current.version == file_version(_bytes(profile_path))
    assert store.current.profile.summary == "The rewritten summary of the candidate."
    snapshots = history.snapshots()
    assert len(snapshots) == 1
    assert snapshots[0].path.read_bytes() == original
    assert snapshots[0].version == base_version
    assert snapshots[0].id.endswith(f"-{base_version}")


async def test_stale_version_conflicts_and_writes_nothing(profile_path: Path) -> None:
    original = _bytes(profile_path)
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    prepared, _ = _prepared(profile_path, summary="Another summary of the candidate.")

    with pytest.raises(ProfileConflict) as raised:
        await writer.save(prepared, "000000000000")

    assert raised.value.current_version == store.current.version
    assert _bytes(profile_path) == original
    assert history.snapshots() == []
    assert store.current.version == file_version(original)


async def test_hand_edit_between_load_and_save_conflicts(profile_path: Path) -> None:
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    base_version = store.current.version
    prepared, _ = _prepared(profile_path, summary="Another summary of the candidate.")
    hand_edited = _bytes(profile_path) + b"# edited by hand\n"
    _write(profile_path, hand_edited)

    with pytest.raises(ProfileConflict) as raised:
        await writer.save(prepared, base_version)

    assert raised.value.current_version == file_version(hand_edited)
    assert _bytes(profile_path) == hand_edited
    assert history.snapshots() == []


async def test_failed_replace_leaves_original_and_no_temp_file(
    profile_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = _bytes(profile_path)
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    prepared, base_version = _prepared(profile_path, summary="Another summary of the candidate.")

    def refuse(source: object, target: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(writer_module.os, "replace", refuse)
    monkeypatch.setattr(writer_module, "RETRY_SECONDS", 0.0)

    with pytest.raises(ProfileWriteError):
        await writer.save(prepared, base_version)

    assert _bytes(profile_path) == original
    leftovers = [path.name for path in profile_path.parent.iterdir() if path.name.startswith(".")]
    assert leftovers == []
    assert history.snapshots() == []
    assert store.current.version == file_version(original)


async def test_retention_keeps_newest_n(profile_path: Path) -> None:
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=5)
    prepared, version = _prepared(profile_path, summary="First rewritten summary of the candidate.")
    for _ in range(7):
        version = await writer.save(prepared, version)

    snapshots = history.snapshots()
    assert len(snapshots) == 5
    assert len(list(history.folder.glob("*.yaml"))) == 5
    assert snapshots == sorted(snapshots, key=lambda item: item.id, reverse=True)


async def test_crlf_is_preserved(profile_path: Path) -> None:
    original = _bytes(profile_path)
    _write(profile_path, original.replace(b"\n", b"\r\n"))
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    prepared, _ = _prepared(profile_path, summary="A rewritten summary of the candidate.")

    await writer.save(prepared, store.current.version)

    saved = _bytes(profile_path)
    assert b"\r\n" in saved
    assert saved.endswith(b"\r\n")
    assert b"\n" not in saved.replace(b"\r\n", b"")
    assert load_profile(profile_path).summary == "A rewritten summary of the candidate."


async def test_missing_final_newline_is_preserved(profile_path: Path) -> None:
    _write(profile_path, _bytes(profile_path).rstrip(b"\n"))
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    prepared, _ = _prepared(profile_path, summary="A rewritten summary of the candidate.")

    await writer.save(prepared, store.current.version)

    assert not _bytes(profile_path).endswith(b"\n")
    assert load_profile(profile_path).summary == "A rewritten summary of the candidate."


async def test_unchanged_save_is_byte_identical(profile_path: Path) -> None:
    original = _bytes(profile_path)
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    prepared, base_version = _prepared(profile_path)

    await writer.save(prepared, base_version)

    assert _bytes(profile_path) == original
    assert len(history.snapshots()) == 1


async def test_concurrent_saves_one_wins(profile_path: Path) -> None:
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    writer = ProfileWriter(store, history, keep=30)
    prepared, base_version = _prepared(
        profile_path, summary="A rewritten summary of the candidate."
    )

    results = await asyncio.gather(
        writer.save(prepared, base_version),
        writer.save(prepared, base_version),
        return_exceptions=True,
    )

    winners = [result for result in results if isinstance(result, str)]
    conflicts = [result for result in results if isinstance(result, ProfileConflict)]
    assert len(winners) == 1
    assert len(conflicts) == 1
    assert file_version(_bytes(profile_path)) == winners[0]
    assert len(history.snapshots()) == 1


async def test_save_reloads_the_store(profile_path: Path) -> None:
    store = ProfileStore.load(profile_path)
    writer = ProfileWriter(store, History(profile_path), keep=30)
    prepared, base_version = _prepared(profile_path, experience=[_renamed_org(store)])

    await writer.save(prepared, base_version)

    assert store.current.profile.experience[0].org == "Globex"
    assert store.current.path == profile_path
    assert load_profile(profile_path).experience[0].org == "Globex"
    assert store.current.evidence_index["exp-1"].label == "Engineer at Globex"


async def test_saved_file_loads_with_the_normal_loader(profile_path: Path) -> None:
    store = ProfileStore.load(profile_path)
    writer = ProfileWriter(store, History(profile_path), keep=30)
    prepared, base_version = _prepared(
        profile_path, summary="A rewritten summary of the candidate."
    )

    await writer.save(prepared, base_version)

    loaded = load_profile(profile_path)
    assert loaded.summary == "A rewritten summary of the candidate."
    assert loaded == store.current.profile


def _renamed_org(store: ProfileStore) -> dict[str, Any]:
    item: dict[str, Any] = EditableProfile.from_profile(store.current.profile).model_dump()[
        "experience"
    ][0]
    item["org"] = "Globex"
    return item


def test_history_read_refuses_unknown_and_foreign_ids(profile_path: Path) -> None:
    history = History(profile_path)
    snapshot = history.snapshot(b"data: 1\n", "abcdef012345")

    assert history.read(snapshot.id) == b"data: 1\n"
    assert [item.id for item in history.snapshots()] == [snapshot.id]
    for bad in ("nope", "../candidate.private", str(snapshot.path), "0" * 22 + "-" + "a" * 12):
        with pytest.raises(UnknownSnapshot):
            history.read(bad)


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_history_folder_is_gitignored() -> None:
    # Snapshots live under profiles/private/, which git ignores.
    result = subprocess.run(
        ["git", "check-ignore", "-q", "backend/profiles/private/history/candidate.private.yaml"],  # noqa: S607
        cwd=REPO_ROOT,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0
