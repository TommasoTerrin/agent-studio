"""Response bodies of the profile editing endpoints."""

from datetime import datetime

from pydantic import BaseModel

from app.profile.editing.models import EditableProfile


class SnapshotView(BaseModel):
    """One history snapshot as the editor lists it."""

    id: str
    timestamp: datetime
    version: str
    current: bool


class EditorStateResponse(BaseModel):
    """`GET /api/v1/profile/edit`: the draft to edit, why it may not be edited, and the history."""

    editable: bool
    reason: str | None
    version: str
    profile: EditableProfile
    limits: dict[str, int]
    history: list[SnapshotView]
