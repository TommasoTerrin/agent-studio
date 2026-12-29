"""Snapshots of the profile file taken before each save (design decision 6).

Snapshots live under ``profiles/private/history/<profile stem>/`` and are named
``<UTC timestamp>-<replaced version>.yaml``: the timestamp sorts lexicographically, so the newest
snapshot is the greatest name and pruning is a plain sort.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path

from app.profile.store import file_version

_STAMP_FORMAT = "%Y%m%dT%H%M%S%fZ"
_NAME = re.compile(r"^(\d{8}T\d{12,}Z)-([0-9a-f]{12})$")


class UnknownSnapshot(Exception):
    """No snapshot with that id exists in this history folder."""


@dataclass(frozen=True)
class Snapshot:
    """One stored copy of the profile file; `current` marks the one matching the file on disk."""

    id: str
    timestamp: datetime
    version: str
    path: Path
    current: bool = False


class History:
    """The snapshot folder of one profile file."""

    def __init__(self, profile_path: Path) -> None:
        self._profile_path = profile_path
        self._folder = profile_path.parent / "history" / profile_path.stem

    @property
    def folder(self) -> Path:
        return self._folder

    def snapshot(self, data: bytes, version: str, moment: datetime | None = None) -> Snapshot:
        """Store `data` (the bytes about to be replaced) as the snapshot of `version`."""
        moment = moment or datetime.now(UTC)
        stamp = moment.astimezone(UTC).strftime(_STAMP_FORMAT)
        name = f"{stamp}-{version}"
        self._folder.mkdir(parents=True, exist_ok=True)
        path = self._folder / f"{name}.yaml"
        path.write_bytes(data)
        return Snapshot(id=name, timestamp=moment.astimezone(UTC), version=version, path=path)

    def list(self) -> Sequence[Snapshot]:
        """Every snapshot, newest first. Files that are not snapshots are ignored."""
        try:
            live = file_version(self._profile_path.read_bytes())
        except OSError:
            live = ""
        snapshots: list[Snapshot] = []
        for path in self._folder.glob("*.yaml"):
            snapshot = self._parse(path)
            if snapshot is not None:
                snapshots.append(replace(snapshot, current=snapshot.version == live))
        snapshots.sort(key=lambda item: item.id, reverse=True)
        return snapshots

    def prune(self, keep: int) -> Sequence[Snapshot]:
        """Delete all but the newest `keep` snapshots; returns the removed ones."""
        snapshots = self.list()
        removed = snapshots[keep:]
        for snapshot in removed:
            snapshot.path.unlink(missing_ok=True)
        return removed

    def discard(self, snapshot: Snapshot) -> None:
        """Remove one snapshot (used when the save it belongs to fails)."""
        snapshot.path.unlink(missing_ok=True)

    def read(self, snapshot_id: str) -> bytes:
        """The bytes of the snapshot `snapshot_id`; `UnknownSnapshot` when it does not exist."""
        path = self._path_of(snapshot_id)
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise UnknownSnapshot(snapshot_id) from None

    def _path_of(self, snapshot_id: str) -> Path:
        # The id is a file name we generated: anything else (``..``, a path, an absolute path) is
        # refused before a single byte is read.
        if _NAME.match(snapshot_id) is None:
            raise UnknownSnapshot(snapshot_id)
        return self._folder / f"{snapshot_id}.yaml"

    @staticmethod
    def _parse(path: Path) -> Snapshot | None:
        match = _NAME.match(path.stem)
        if match is None:
            return None
        stamp, version = match.groups()
        return Snapshot(
            id=path.stem,
            timestamp=datetime.strptime(stamp, _STAMP_FORMAT).replace(tzinfo=UTC),
            version=version,
            path=path,
        )
