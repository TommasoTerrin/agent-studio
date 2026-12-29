"""The live profile: one immutable snapshot, swapped on save (design decisions 1 and 2).

Nothing else in the app holds a profile object: readers go through ``store.current``, so a save or a
reload is a single reference assignment.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from app.profile.cv.assets import CvAssets, prepare_cv_assets
from app.profile.evidence import EvidenceIndex
from app.profile.loader import ProfileError, load_profile
from app.profile.schema import Profile

VERSION_LENGTH = 12


def file_version(data: bytes) -> str:
    """The version token of a profile file: the first 12 hex characters of its SHA-256."""
    return hashlib.sha256(data).hexdigest()[:VERSION_LENGTH]


@dataclass(frozen=True)
class LoadedProfile:
    """Everything derived from the profile file at one point in time; immutable on purpose."""

    profile: Profile
    evidence_index: EvidenceIndex
    cv_assets: CvAssets
    version: str
    path: Path


def build_snapshot(path: Path) -> LoadedProfile:
    """Read `path` and build every derived artifact. Raises `ProfileError` naming the problem."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        raise ProfileError(f"candidate profile not found: {path}") from None
    except OSError as exc:
        raise ProfileError(f"candidate profile unreadable: {path} ({exc.strerror})") from None
    profile = load_profile(path)
    return LoadedProfile(
        profile=profile,
        evidence_index=EvidenceIndex.from_profile(profile),
        cv_assets=prepare_cv_assets(profile, path.parent),
        version=file_version(data),
        path=path,
    )


class ProfileStore:
    """Holds the current snapshot. A reload or register builds everything before swapping."""

    def __init__(self, path: Path, current: LoadedProfile) -> None:
        self._path = path
        self._current = current

    @classmethod
    def load(cls, path: str | Path) -> "ProfileStore":
        """Build the first snapshot from `path`. Raises `ProfileError` naming the problem."""
        file = Path(path)
        return cls(file, build_snapshot(file))

    @classmethod
    def from_profile(
        cls, profile: Profile, path: str | Path = "profile.yaml", cv_assets: CvAssets | None = None
    ) -> "ProfileStore":
        """A store over an in-memory profile (tests): the version digests its content."""
        file = Path(path)
        snapshot = LoadedProfile(
            profile=profile,
            evidence_index=EvidenceIndex.from_profile(profile),
            cv_assets=cv_assets or CvAssets(),
            version=file_version(profile.model_dump_json().encode("utf-8")),
            path=file,
        )
        return cls(file, snapshot)

    @property
    def current(self) -> LoadedProfile:
        """The snapshot every reader uses. Never mutated, only replaced."""
        return self._current

    def reload(self) -> LoadedProfile:
        """Re-read the file and swap the snapshot. On any error the previous one stays in use."""
        return self.register(build_snapshot(self._path))

    def register(self, snapshot: LoadedProfile) -> LoadedProfile:
        """Swap in a snapshot built elsewhere (the writer, after a validated save)."""
        self._current = snapshot
        return snapshot
