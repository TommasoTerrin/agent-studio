"""Restore a history snapshot as a new profile version (design decision 6).

The snapshot is read through the normal YAML loader, validated with the current schema, its
``metadata.retired_ids`` are merged with the ones the current file records, and the result is saved
through the writer, which snapshots the replaced file. A restore that removes newer items retires
their ids, so the replaced file can then only be copied back by hand. An invalid snapshot never
touches the file.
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
from app.profile.editing.writer import ProfileAssetsInvalid, ProfileWriter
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


_ID_LISTS = ("experience", "projects", "skill_groups")


def _current_ids(current: Profile) -> list[str]:
    """Every live item and detail id of the current profile, in document order."""
    ids: list[str] = []
    for item in (*current.experience, *current.projects, *current.skill_groups):
        ids.append(item.id)
        ids.extend(detail.id for detail in item.details)
    return ids


def _snapshot_ids(data: dict[str, object]) -> set[str]:
    """Every item and detail id the snapshot mapping declares (before validation)."""
    ids: set[str] = set()
    for name in _ID_LISTS:
        items = data.get(name)
        if not isinstance(items, list):
            continue
        for raw in cast("list[object]", items):
            item = _as_map(raw)
            if item is None:
                continue
            if isinstance(item.get("id"), str):
                ids.add(cast("str", item["id"]))
            details = item.get("details")
            if isinstance(details, list):
                for raw_detail in cast("list[object]", details):
                    detail = _as_map(raw_detail)
                    if detail is not None and isinstance(detail.get("id"), str):
                        ids.add(cast("str", detail["id"]))
    return ids


def _retired(current: Profile, data: dict[str, object], metadata: dict[str, object]) -> list[str]:
    """Current retired ids, then the snapshot's own, then the live ids the restore removes.

    An id created after the snapshot disappears with the restore: it is retired like a deletion,
    so it is never generated again for a different item.
    """
    retired = list(current.metadata.retired_ids)
    recorded = metadata.get("retired_ids")
    if isinstance(recorded, list):
        values = cast("list[object]", recorded)
        retired.extend(
            str(value) for value in values if isinstance(value, str) and value not in retired
        )
    kept = _snapshot_ids(data)
    retired.extend(i for i in _current_ids(current) if i not in kept and i not in retired)
    return retired


def _candidate(current: Profile, plain: object) -> tuple[Profile, list[str]]:
    """Validate the snapshot mapping with the current retired ids merged in.

    The visibility flags (`synthetic`, `public`) and the schema version are the current file's:
    a restore changes the content, never who may see the CV.
    """
    data = _as_map(plain)
    if data is None:
        raise SnapshotInvalid([Problem(loc=(), msg="the snapshot is not a YAML mapping")])
    metadata = _as_map(data.get("metadata"))
    if metadata is None:
        raise SnapshotInvalid([Problem(loc=("metadata",), msg="the snapshot has no metadata")])
    retired = _retired(current, data, metadata)
    data["metadata"] = {
        **metadata,
        "synthetic": current.metadata.synthetic,
        "public": current.metadata.public,
        "version": current.metadata.version,
        "retired_ids": retired,
    }
    try:
        return Profile.model_validate(data), retired
    except ValidationError as exc:
        raise SnapshotInvalid(problems_from(exc)) from None


def _keep_visibility(tree: object, current: Profile) -> None:
    """Write the current `synthetic`/`public` flags into the restored tree (absent stays absent)."""
    metadata = cast("dict[str, object]", cast("dict[str, object]", tree)["metadata"])
    for key in ("synthetic", "public"):
        value: bool = getattr(current.metadata, key)
        if value or key in metadata:
            metadata[key] = value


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
        text = history.read(snapshot.id).decode("utf-8").replace("\r\n", "\n")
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
        text = history.read(snapshot.id).decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise SnapshotInvalid([Problem(loc=(), msg="the snapshot is not UTF-8")]) from None
    try:
        tree = load_yaml_text(text)
    except MarkedYAMLError:
        raise SnapshotInvalid([_YAML_PROBLEM]) from None
    candidate, retired = _candidate(current, to_plain(tree))
    set_retired_ids(tree, retired)
    _keep_visibility(tree, current)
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
    try:
        return await writer.save(prepared, base_version)
    except ProfileAssetsInvalid as exc:
        raise SnapshotInvalid(exc.problems) from None
