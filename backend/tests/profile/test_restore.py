"""Tests for history listing and restore (`app.profile.editing.restore`)."""

from pathlib import Path
from typing import Any

import pytest

from app.profile.editing.history import History
from app.profile.editing.models import EditableProfile, Problem, prepare_edit
from app.profile.editing.restore import (
    SnapshotInvalid,
    SnapshotNotFound,
    prepare_restore,
    read_snapshot,
    restore,
)
from app.profile.editing.writer import ProfileConflict, ProfileWriter
from app.profile.loader import load_profile
from app.profile.store import ProfileStore, file_version
from app.profile.yaml_io import dump_yaml, load_yaml_text

ORIGINAL_SUMMARY = "A short summary of the fictional candidate."


def _bytes(path: Path) -> bytes:
    return path.read_bytes()


def _text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _write(path: Path, data: bytes) -> None:
    path.write_bytes(data)


def _data(profile_data: dict[str, Any]) -> dict[str, Any]:
    profile_data["metadata"] = {"synthetic": False, "public": False, "version": 2}
    return profile_data


@pytest.fixture
def profile_path(tmp_path: Path, profile_data: dict[str, Any]) -> Path:
    path = tmp_path / "candidate.private.yaml"
    _write(path, dump_yaml(_data(profile_data)).encode("utf-8"))
    return path


@pytest.fixture
def stack(profile_path: Path) -> tuple[ProfileStore, History, ProfileWriter]:
    store = ProfileStore.load(profile_path)
    history = History(profile_path)
    return store, history, ProfileWriter(store, history, keep=30)


async def _edit(
    profile_path: Path, store: ProfileStore, writer: ProfileWriter, **changes: Any
) -> str:
    draft: dict[str, Any] = EditableProfile.from_profile(store.current.profile).model_dump()
    draft.update(changes)
    prepared = prepare_edit(
        load_yaml_text(_text(profile_path)),
        store.current.profile,
        EditableProfile.model_validate(draft),
    )
    return await writer.save(prepared, store.current.version)


async def test_restore_creates_a_new_version_and_snapshot(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    original = _bytes(profile_path)
    v0 = store.current.version
    v1 = await _edit(profile_path, store, writer, summary="An edited summary of the candidate.")
    [snapshot_before_edit] = history.list()

    v2 = await restore(store, history, writer, snapshot_before_edit.id, v1)

    assert v2 != v1
    assert _bytes(profile_path) == original
    assert store.current.profile.summary == ORIGINAL_SUMMARY
    assert store.current.version == v2 == file_version(original)
    assert load_profile(profile_path).summary == ORIGINAL_SUMMARY
    snapshots = history.list()
    assert [item.version for item in snapshots] == [v1, v0]
    assert [item.current for item in snapshots] == [False, True]


async def test_restore_can_be_undone(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    v1 = await _edit(profile_path, store, writer, summary="An edited summary of the candidate.")
    [before_edit] = history.list()
    await restore(store, history, writer, before_edit.id, v1)
    edited_snapshot = history.list()[0]

    v3 = await restore(store, history, writer, edited_snapshot.id, store.current.version)

    assert store.current.profile.summary == "An edited summary of the candidate."
    assert v3 == v1
    snapshots = history.list()
    # Each restore snapshots the content it replaces: the current content is the edited one again.
    assert [item.version for item in snapshots] == [before_edit.version, v1, before_edit.version]
    assert [item.current for item in snapshots] == [False, True, False]


async def test_unknown_snapshot(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    original = _bytes(profile_path)

    with pytest.raises(SnapshotNotFound):
        await restore(store, history, writer, "nope", store.current.version)
    with pytest.raises(SnapshotNotFound):
        prepare_restore(history, store.current.profile, "20260101T000000000000Z-000000000000")

    assert _bytes(profile_path) == original
    assert history.list() == []


async def test_snapshot_invalid_under_current_schema(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    original = _bytes(profile_path)
    invalid = _text(profile_path) + "\nmystery: 1\n"
    snapshot = history.snapshot(invalid.encode("utf-8"), "111111111111")

    with pytest.raises(SnapshotInvalid) as raised:
        await restore(store, history, writer, snapshot.id, store.current.version)

    assert raised.value.problems == [
        Problem(loc=("mystery",), msg="Extra inputs are not permitted")
    ]
    assert _bytes(profile_path) == original
    assert [item.id for item in history.list()] == [snapshot.id]

    view = read_snapshot(history, store.current.profile, snapshot.id)
    assert view.profile is None
    assert view.changes == []
    assert view.problems == raised.value.problems


async def test_read_snapshot_shows_before_and_after(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    await _edit(profile_path, store, writer, summary="An edited summary of the candidate.")
    [before_edit] = history.list()

    view = read_snapshot(history, store.current.profile, before_edit.id)

    assert view.snapshot.id == before_edit.id
    assert view.problems == []
    assert view.profile is not None and view.profile.summary == ORIGINAL_SUMMARY
    assert [(change.path, change.before, change.after) for change in view.changes] == [
        ("summary", "An edited summary of the candidate.", ORIGINAL_SUMMARY)
    ]


async def test_retired_ids_are_merged_on_restore(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    v0 = store.current.version
    draft: dict[str, Any] = EditableProfile.from_profile(store.current.profile).model_dump()
    draft["projects"].append(
        {
            "id": None,
            "group": "software_oss",
            "name": "Side Tool",
            "description": "A small tool.",
            "url": None,
            "details": [],
        }
    )
    v1 = await _edit(profile_path, store, writer, projects=draft["projects"])
    added_id = next(item.id for item in store.current.profile.projects if item.name == "Side Tool")
    remaining: list[dict[str, Any]] = EditableProfile.from_profile(
        store.current.profile
    ).model_dump()["projects"][:-1]
    await _edit(profile_path, store, writer, projects=remaining)
    assert store.current.profile.metadata.retired_ids == [added_id]
    assert v1 != v0
    snapshot_of_v0 = next(item for item in history.list() if item.version == v0)

    await restore(store, history, writer, snapshot_of_v0.id, store.current.version)

    restored = load_profile(profile_path)
    assert restored.metadata.retired_ids == [added_id]
    assert [item.id for item in restored.projects] == ["proj-1"]


async def test_restore_retires_ids_created_after_the_snapshot(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    v0 = store.current.version
    draft: dict[str, Any] = EditableProfile.from_profile(store.current.profile).model_dump()
    draft["projects"].append(
        {
            "id": None,
            "group": "software_oss",
            "name": "Side Tool",
            "description": "A small tool.",
            "url": None,
            "details": [{"id": None, "text": "Built in a weekend."}],
        }
    )
    await _edit(profile_path, store, writer, projects=draft["projects"])
    added = next(item for item in store.current.profile.projects if item.name == "Side Tool")
    snapshot_of_v0 = next(item for item in history.list() if item.version == v0)

    await restore(store, history, writer, snapshot_of_v0.id, store.current.version)

    restored = load_profile(profile_path)
    assert [item.id for item in restored.projects] == ["proj-1"]
    assert added.id in restored.metadata.retired_ids
    assert all(detail.id in restored.metadata.retired_ids for detail in added.details)


async def test_restore_refuses_a_snapshot_with_a_missing_image(
    profile_path: Path,
    profile_data: dict[str, Any],
    stack: tuple[ProfileStore, History, ProfileWriter],
) -> None:
    store, history, writer = stack
    original = _bytes(profile_path)
    data = _data(profile_data)
    data["education"][0]["badge"] = "badge-renamed.png"
    snapshot = history.snapshot(dump_yaml(data).encode("utf-8"), "222222222222")

    with pytest.raises(SnapshotInvalid) as raised:
        await restore(store, history, writer, snapshot.id, store.current.version)

    assert any("badge" in ".".join(map(str, p.loc)) + p.msg for p in raised.value.problems)
    assert _bytes(profile_path) == original
    assert store.current.version == file_version(original)


async def test_restore_keeps_the_current_visibility_flags(
    profile_path: Path,
    profile_data: dict[str, Any],
    stack: tuple[ProfileStore, History, ProfileWriter],
) -> None:
    store, history, writer = stack
    data = _data(profile_data)
    data["metadata"]["public"] = True
    snapshot = history.snapshot(dump_yaml(data).encode("utf-8"), "333333333333")

    await restore(store, history, writer, snapshot.id, store.current.version)

    restored = load_profile(profile_path)
    assert restored.metadata.public is False
    assert restored.metadata.synthetic is False


async def test_restore_refuses_a_snapshot_declaring_a_retired_id(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    await _edit(profile_path, store, writer, experience=[])
    assert store.current.profile.metadata.retired_ids == ["exp-1", "exp-1.d1"]
    [snapshot_with_exp] = history.list()

    with pytest.raises(SnapshotInvalid) as raised:
        prepare_restore(history, store.current.profile, snapshot_with_exp.id)

    messages = [problem.msg for problem in raised.value.problems]
    assert any("exp-1" in message for message in messages), messages


async def test_restore_conflicts_on_stale_version(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    v0 = store.current.version
    await _edit(profile_path, store, writer, summary="An edited summary of the candidate.")
    edited = _bytes(profile_path)
    [snapshot_of_v0] = history.list()

    with pytest.raises(ProfileConflict):
        await restore(store, history, writer, snapshot_of_v0.id, v0)

    assert _bytes(profile_path) == edited
    assert store.current.version == file_version(edited)


async def test_snapshot_id_cannot_escape_the_history_folder(
    profile_path: Path, stack: tuple[ProfileStore, History, ProfileWriter]
) -> None:
    store, history, writer = stack
    outside = profile_path.parent / "outside.yaml"
    _write(outside, _bytes(profile_path))
    await _edit(profile_path, store, writer, summary="An edited summary of the candidate.")

    for bad in ("../outside", "../outside.yaml", str(outside), str(profile_path)):
        with pytest.raises(SnapshotNotFound):
            prepare_restore(history, store.current.profile, bad)
        with pytest.raises(SnapshotNotFound):
            await restore(store, history, writer, bad, store.current.version)
