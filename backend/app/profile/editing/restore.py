"""Restore a history snapshot as a new profile version (design decision 6).

The snapshot is read through the normal YAML loader, validated with the current schema, its
``metadata.retired_ids`` are merged with the ones the current file records, and the result is saved
through the writer, so a restore can itself be undone. An invalid snapshot never touches the file.
"""

from dataclasses import dataclass
from typing import cast

from pydantic import ValidationError
from ruamel.yaml.error import MarkedYAMLError

from app.profile.editing.history import History, Snapshot
from app.profile.editing.merge import Change, diff_profiles, set_retired_ids
from app.profile.editing.models import (
    Prepared,
    Problem,
    problems_from,
)
from app.profile.editing.writer import ProfileWriter
from app.profile.schema import Profile
from app.profile.store import ProfileStore
from app.profile.yaml_io import dump_yaml, load_yaml_text, to_plain

_YAML_PROBLEM = Problem(loc=(), msg="the snapshot is not valid YAML")


class SnapshotNotFound(Exception):
    """The named snapshot is not in the history (404 `snapshot_not_found`)."""


class SnapshotInvalid(Exception):
    """The snapshot does not validate under the current schema (422 `snapshot_invalid`)."""

    def __init__(self, problems: list[Problem]) -> None:
        super().__init__("the snapshot does not validate")
        self.problems = problems


@dataclass(frozen=True)
class SnapshotRead:
    """A snapshot as the history view shows it: before/after when valid, problems otherwise."""

    snapshot: Snapshot
    profile: Profile | None
    changes: list[Change]
    problems: list[Problem]


@dataclass(frozen=True)
class Restore:
    """A validated restore ready to be saved."""

    snapshot: Snapshot
    prepared: Prepared


def _find(history: History, snapshot_id: str) -> Snapshot:
    for snapshot in history.list():
        if snapshot.id == snapshot_id:
            return snapshot
    raise SnapshotNotFound(snapshot_id)


def _as_map(value: object) -> dict[str, object] | None:
    return cast("dict[str, object]", value) if isinstance(value, dict) else None


def _retired(current: Profile, metadata: dict[str, object]) -> list[str]:
    """The current retired ids plus the ones the snapshot itself records, in that order."""
    retired = list(current.metadata.retired_ids)
    recorded = metadata.get("retired_ids")
    if isinstance(recorded, list):
        values = cast("list[object]", recorded)
        retired.extend(
            str(value) for value in values if isinstance(value, str) and value not in retired
        )
    return retired


def _candidate(current: Profile, plain: object) -> tuple[Profile, list[str]]:
    """Validate the snapshot mapping with the current retired ids merged in."""
    data = _as_map(plain)
    if data is None:
        raise SnapshotInvalid([Problem(loc=(), msg="the snapshot is not a YAML mapping")])
    metadata = _as_map(data.get("metadata"))
    if metadata is None:
        raise SnapshotInvalid([Problem(loc=("metadata",), msg="the snapshot has no metadata")])
    retired = _retired(current, metadata)
    data["metadata"] = {**metadata, "retired_ids": retired}
    try:
        return Profile.model_validate(data), retired
    except ValidationError as exc:
        raise SnapshotInvalid(problems_from(exc)) from None


def _verify(tree: object, candidate: Profile) -> None:
    try:
        reparsed = Profile.model_validate(to_plain(load_yaml_text(dump_yaml(tree))))
    except (MarkedYAMLError, ValidationError) as exc:
        raise SnapshotInvalid(
            [Problem(loc=(), msg="the snapshot does not survive a round trip")]
        ) from exc
    if reparsed != candidate:
        raise SnapshotInvalid([Problem(loc=(), msg="the snapshot does not survive a round trip")])


def read_snapshot(history: History, current: Profile, snapshot_id: str) -> SnapshotRead:
    """Read one snapshot for the history view. Never raises for an invalid snapshot."""
    snapshot = _find(history, snapshot_id)
    try:
        text = history.read(snapshot.id).decode("utf-8")
    except UnicodeDecodeError:
        return SnapshotRead(snapshot, None, [], [Problem(loc=(), msg="the snapshot is not UTF-8")])
    try:
        tree = load_yaml_text(text)
    except MarkedYAMLError:
        return SnapshotRead(snapshot, None, [], [_YAML_PROBLEM])
    try:
        candidate, _retired_ids = _candidate(current, to_plain(tree))
    except SnapshotInvalid as exc:
        return SnapshotRead(snapshot, None, [], exc.problems)
    return SnapshotRead(snapshot, candidate, diff_profiles(current, candidate), [])


def prepare_restore(history: History, current: Profile, snapshot_id: str) -> Restore:
    """Validate `snapshot_id` and build what the writer saves; `SnapshotInvalid` otherwise."""
    snapshot = _find(history, snapshot_id)
    try:
        text = history.read(snapshot.id).decode("utf-8")
    except UnicodeDecodeError:
        raise SnapshotInvalid([Problem(loc=(), msg="the snapshot is not UTF-8")]) from None
    try:
        tree = load_yaml_text(text)
    except MarkedYAMLError:
        raise SnapshotInvalid([_YAML_PROBLEM]) from None
    candidate, retired = _candidate(current, to_plain(tree))
    set_retired_ids(tree, retired)
    _verify(tree, candidate)
    prepared = Prepared(
        profile=candidate,
        retired_ids=retired,
        new_ids=[],
        tree=tree,
        changes=diff_profiles(current, candidate),
    )
    return Restore(snapshot=snapshot, prepared=prepared)


async def restore(
    store: ProfileStore,
    history: History,
    writer: ProfileWriter,
    snapshot_id: str,
    base_version: str,
) -> str:
    """Save the snapshot as the new profile content; returns the new version token."""
    prepared = prepare_restore(history, store.current.profile, snapshot_id).prepared
    return await writer.save(prepared, base_version)
