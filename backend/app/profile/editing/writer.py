"""Atomic, format-preserving save of an edited profile (design decision 6).

Every write goes through one `asyncio.Lock`, checks that the file on disk is still the version the
user edited (409 `profile_conflict` otherwise), snapshots the bytes it is about to replace, then
replaces the file with a temp file in the same folder and reloads the store.
"""

import asyncio
import contextlib
import os
from pathlib import Path
from uuid import uuid4

from app.profile.cv.assets import prepare_cv_assets
from app.profile.editing.history import History
from app.profile.editing.models import Prepared, Problem
from app.profile.loader import ProfileError
from app.profile.schema import Profile
from app.profile.store import LoadedProfile, ProfileStore, build_snapshot, file_version
from app.profile.yaml_io import dump_yaml, line_ending

ATTEMPTS = 3
RETRY_SECONDS = 0.05


class ProfileConflict(Exception):
    """The file on disk is no longer the version the edit started from."""

    def __init__(self, current_version: str) -> None:
        super().__init__("the profile file changed on disk")
        self.current_version = current_version


class ProfileWriteError(Exception):
    """The new file could not be written; the original file is untouched."""


class ProfileAssetsInvalid(Exception):
    """An image the new content names is missing or unusable; nothing was written (422)."""

    def __init__(self, problems: list[Problem]) -> None:
        super().__init__("an image of the profile cannot be used")
        self.problems = problems


def asset_problems(profile: Profile, profile_dir: Path) -> list[Problem]:
    """The CV images of `profile` as a problem list: empty when photo and badges all load."""
    try:
        prepare_cv_assets(profile, profile_dir)
    except ProfileError as exc:
        return [Problem(loc=(), msg=str(exc))]
    return []


def _with_final_newline(text: str, original: str, newline: str) -> str:
    if original.endswith("\n"):
        return text
    ending = "\r\n" if newline == "\r\n" else "\n"
    return text[: -len(ending)] if text.endswith(ending) else text


class ProfileWriter:
    """The only code that writes the profile file."""

    def __init__(self, store: ProfileStore, history: History, keep: int) -> None:
        self._store = store
        self._history = history
        self._keep = keep
        self._lock = asyncio.Lock()

    async def save(self, prepared: Prepared, base_version: str) -> str:
        """Write `prepared` over the file if it is still `base_version`; returns the new version."""
        async with self._lock:
            path = self._store.current.path
            try:
                original = path.read_bytes()
            except OSError as exc:
                raise ProfileWriteError(f"the profile file is unreadable: {path}") from exc
            current_version = file_version(original)
            if current_version != base_version:
                raise ProfileConflict(current_version)
            problems = asset_problems(prepared.profile, path.parent)
            if problems:
                raise ProfileAssetsInvalid(problems)
            data = self._render(prepared, original)
            try:
                snapshot = self._history.snapshot(original, current_version)
            except OSError as exc:
                raise ProfileWriteError("the history snapshot could not be written") from exc
            try:
                await self._replace(path, data)
            except OSError as exc:
                self._history.discard(snapshot)
                raise ProfileWriteError(f"the profile file could not be written: {path}") from exc
            # The profile is already replaced: a locked old snapshot must not fail the save.
            with contextlib.suppress(OSError):
                self._history.prune(self._keep)
            return self._reload(path).version

    def _render(self, prepared: Prepared, original: bytes) -> bytes:
        try:
            original_text = original.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ProfileWriteError("the profile file is not UTF-8") from exc
        newline = line_ending(original_text)
        text = dump_yaml(prepared.tree, newline)
        return _with_final_newline(text, original_text, newline).encode("utf-8")

    async def _replace(self, path: Path, data: bytes) -> None:
        """Temp file in the same folder, then `os.replace`, retrying while OneDrive holds a lock."""
        temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temp.write_bytes(data)
            for attempt in range(ATTEMPTS):
                try:
                    os.replace(temp, path)
                    return
                except OSError:
                    if attempt == ATTEMPTS - 1:
                        raise
                    await asyncio.sleep(RETRY_SECONDS)
        finally:
            temp.unlink(missing_ok=True)

    def _reload(self, path: Path) -> LoadedProfile:
        try:
            return self._store.register(build_snapshot(path))
        except Exception as exc:  # the file is on disk: the next request reloads it
            raise ProfileWriteError(f"the written profile could not be reloaded: {exc}") from exc
