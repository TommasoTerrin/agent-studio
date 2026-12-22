"""Editor state and permissions (design decision 3, spec "Only an administrator edits").

HTTP rules, in this order: anonymous is 401 (handled by the auth dependency); a non-administrator
gets 404 when the profile is private (as ``GET /cv``) and 403 ``forbidden`` otherwise; an
administrator gets the state, which says whether the file is editable and why not.
"""

from pathlib import Path
from typing import Any

from pydantic import ValidationError
from ruamel.yaml.error import MarkedYAMLError

from app.core.errors import AppError, NotFoundError
from app.models.user import User
from app.modules.cv_editing.schemas import (
    ChangeView,
    EditorStateResponse,
    NewIdView,
    PreviewResponse,
    SnapshotView,
)
from app.profile.cv.assets import prepare_cv_assets
from app.profile.cv.render import render_cv
from app.profile.editing.access import Editable, ReadOnly, profile_access
from app.profile.editing.history import History, Snapshot
from app.profile.editing.models import (
    EditableProfile,
    EditError,
    MergeError,
    Prepared,
    Problem,
    prepare_edit,
    problems_from,
)
from app.profile.editing.writer import ProfileConflict, ProfileWriteError, ProfileWriter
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
from app.profile.yaml_io import load_yaml_text, yaml_error_position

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


def invalid(problems: list[Problem]) -> AppError:
    """422 `profile_invalid`: one entry per problem, field path and message only."""
    return AppError(
        "profile_invalid",
        422,
        "Profile draft invalid",
        problems=[{"loc": list(problem.loc), "msg": problem.msg} for problem in problems],
    )


def conflict(current_version: str) -> AppError:
    """409 `profile_conflict` carrying the version the file has now."""
    return AppError(
        "profile_conflict",
        409,
        "Profile changed",
        "Reload the editor state and try again.",
        version=current_version,
    )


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

    def _writable(self, snapshot: LoadedProfile) -> None:
        if isinstance(profile_access(snapshot.profile, snapshot.path), ReadOnly):
            raise read_only()

    def _tree(self, snapshot: LoadedProfile) -> object:
        """The round-trip YAML tree of the file on disk, or 409 naming line and column."""
        path = snapshot.path
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise unreadable("the profile file cannot be read") from exc
        try:
            return load_yaml_text(text)
        except MarkedYAMLError as exc:
            raise unreadable(yaml_error_position(exc)) from None

    def _draft(self, raw: dict[str, Any]) -> EditableProfile:
        try:
            return EditableProfile.model_validate(raw)
        except ValidationError as exc:
            raise invalid(problems_from(exc)) from None

    def _prepare(self, snapshot: LoadedProfile, raw: dict[str, Any]) -> Prepared:
        tree = self._tree(snapshot)
        draft = self._draft(raw)
        try:
            return prepare_edit(tree, snapshot.profile, draft)
        except EditError as exc:
            raise invalid(exc.problems) from None
        except MergeError as exc:
            raise AppError(
                "profile_merge_failed", 500, "Internal error", "The edit could not be merged."
            ) from exc

    def preview(self, user: User, raw: dict[str, Any]) -> PreviewResponse:
        """`POST /api/v1/cv/preview`: the CV of the draft and its changes; writes nothing."""
        require_editor(user, self._store.current)
        snapshot = self.refresh()
        self._writable(snapshot)
        prepared = self._prepare(snapshot, raw)
        assets = prepare_cv_assets(prepared.profile, snapshot.path.parent)
        html = render_cv(prepared.profile, assets, version=snapshot.version)
        return PreviewResponse(
            html=html,
            changes=[
                ChangeView(
                    path=change.path,
                    label=change.label,
                    before=change.before,
                    after=change.after,
                )
                for change in prepared.changes
            ],
            new_ids=[NewIdView(path=item.path, id=item.id) for item in prepared.new_ids],
            version=snapshot.version,
        )

    async def save(self, user: User, base_version: str, raw: dict[str, Any]) -> str:
        """`PUT /api/v1/profile`: validate the draft against `base_version`, then write it."""
        require_editor(user, self._store.current)
        self._writable(self._store.current)
        snapshot = self.refresh()
        if snapshot.version != base_version:
            raise conflict(snapshot.version)
        prepared = self._prepare(snapshot, raw)
        try:
            return await self._writer.save(prepared, base_version)
        except ProfileConflict as exc:
            raise conflict(exc.current_version) from None
        except ProfileWriteError as exc:
            raise AppError(
                "profile_write_failed",
                500,
                "Internal error",
                "The profile file could not be written.",
            ) from exc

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
