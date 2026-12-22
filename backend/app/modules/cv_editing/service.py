"""Editor state and permissions (design decision 3, spec "Only an administrator edits").

HTTP rules, in this order: anonymous is 401 (handled by the auth dependency); a non-administrator
gets 404 when the profile is private (as ``GET /cv``) and 403 ``forbidden`` otherwise; an
administrator gets the state, which says whether the file is editable and why not.
"""

from pathlib import Path

from app.core.errors import AppError, NotFoundError
from app.models.user import User
from app.modules.cv_editing.schemas import EditorStateResponse, SnapshotView
from app.profile.editing.access import Editable, profile_access
from app.profile.editing.history import History, Snapshot
from app.profile.editing.models import EditableProfile
from app.profile.editing.writer import ProfileWriter
from app.profile.loader import ProfileError
from app.profile.schema import (
    MAX_DETAILS,
    MAX_EDUCATION,
    MAX_EXPERIENCE,
    MAX_HEADLINE_OPTIONS,
    MAX_LANGUAGES,
    MAX_PRACTICE_ITEMS,
    MAX_PROJECTS,
    MAX_SKILL_GROUPS,
    MAX_SKILL_ITEMS,
    MAX_SUMMARY_CHARS,
    MAX_SUMMARY_WORDS,
)
from app.profile.store import LoadedProfile, ProfileStore, file_version

LIMITS: dict[str, int] = {
    "headline_options": MAX_HEADLINE_OPTIONS,
    "experience": MAX_EXPERIENCE,
    "education": MAX_EDUCATION,
    "languages": MAX_LANGUAGES,
    "skill_groups": MAX_SKILL_GROUPS,
    "skill_items": MAX_SKILL_ITEMS,
    "projects": MAX_PROJECTS,
    "details": MAX_DETAILS,
    "practice_items": MAX_PRACTICE_ITEMS,
    "summary_words": MAX_SUMMARY_WORDS,
    "summary_chars": MAX_SUMMARY_CHARS,
}


def unreadable(detail: str) -> AppError:
    """The file on disk cannot be read as a profile; `detail` names positions, never text."""
    return AppError("profile_unreadable", 409, "Profile unreadable", detail)


def read_only() -> AppError:
    return AppError(
        "profile_read_only",
        409,
        "Profile is read-only",
        "The active profile cannot be edited.",
    )


def require_editor(user: User, snapshot: LoadedProfile) -> None:
    """Non-administrators: 404 for a private profile, 403 `forbidden` otherwise."""
    if user.role == "admin":
        return
    metadata = snapshot.profile.metadata
    if not (metadata.synthetic or metadata.public):
        raise NotFoundError()
    raise AppError("forbidden", 403, "Forbidden", "Administrator role required.")


def _snapshot_view(snapshot: Snapshot) -> SnapshotView:
    return SnapshotView(
        id=snapshot.id,
        timestamp=snapshot.timestamp,
        version=snapshot.version,
        current=snapshot.current,
    )


class CvEditingService:
    """Per-app editor: the store to refresh, the history folder and the one writer lock."""

    def __init__(self, store: ProfileStore, history_keep: int) -> None:
        self._store = store
        self._history = History(store.current.path)
        self._writer = ProfileWriter(store, self._history, history_keep)

    @property
    def history(self) -> History:
        return self._history

    @property
    def writer(self) -> ProfileWriter:
        return self._writer

    def refresh(self) -> LoadedProfile:
        """The profile as it is on disk now: reloads the store when the file changed by hand."""
        path = self._store.current.path
        try:
            data = path.read_bytes()
        except OSError as exc:
            raise unreadable("the profile file cannot be read") from exc
        if file_version(data) == self._store.current.version:
            return self._store.current
        try:
            return self._store.reload()
        except ProfileError as exc:
            raise unreadable(_detail(exc, path)) from None

    def state(self, user: User) -> EditorStateResponse:
        """`GET /api/v1/profile/edit`: the draft, the access reason, the version and the history."""
        require_editor(user, self._store.current)
        snapshot = self.refresh()
        access = profile_access(snapshot.profile, snapshot.path)
        editable = isinstance(access, Editable)
        return EditorStateResponse(
            editable=editable,
            reason=None if isinstance(access, Editable) else access.reason,
            version=snapshot.version,
            profile=EditableProfile.from_profile(snapshot.profile),
            limits=dict(LIMITS),
            history=[_snapshot_view(item) for item in self._history.list()],
        )


def _detail(exc: Exception, path: Path) -> str:
    """A loader message with the server path removed: positions and field names only."""
    return " ".join(str(exc).replace(str(path), "profile").split())
