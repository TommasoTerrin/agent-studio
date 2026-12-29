"""Request and response bodies of the profile editing endpoints."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from app.agents.cv_editor.schemas import INSTRUCTION_MAX, Target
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
    proposal_cost: int


class PreviewRequest(BaseModel):
    """`POST /api/v1/cv/preview`: the draft. Validated by the service (`profile_invalid`)."""

    draft: dict[str, Any]


class ChangeView(BaseModel):
    """One changed field: the JSON path, the human label and the before/after text."""

    path: str
    label: str
    before: str | None
    after: str | None


class NewIdView(BaseModel):
    """An id the application would generate for a new item."""

    path: str
    id: str


class PreviewResponse(BaseModel):
    html: str
    changes: list[ChangeView]
    new_ids: list[NewIdView]
    version: str


class SaveRequest(BaseModel):
    base_version: str
    draft: dict[str, Any]


class SaveResponse(BaseModel):
    version: str


class ProblemView(BaseModel):
    """One problem: where and what, never the text of the profile."""

    loc: list[str | int]
    msg: str


class HistoryResponse(BaseModel):
    """`GET /api/v1/profile/history`: every snapshot, newest first."""

    history: list[SnapshotView]


class SnapshotDetailResponse(BaseModel):
    """`GET /api/v1/profile/history/{id}`: the snapshot as a draft, or why it does not load."""

    snapshot: SnapshotView
    profile: EditableProfile | None
    changes: list[ChangeView]
    problems: list[ProblemView]


class RestoreRequest(BaseModel):
    base_version: str
    snapshot_id: str


class RestoreResponse(BaseModel):
    version: str


class ProposalRequest(BaseModel):
    """`POST /api/v1/profile/proposals`: what to rewrite, an instruction, the base version."""

    target: Target
    instruction: str | None = Field(default=None, max_length=INSTRUCTION_MAX)
    base_version: str


class ProposalResponse(BaseModel):
    """The started rewrite run and the hidden conversation it lives in."""

    run_id: uuid.UUID
    conversation_id: uuid.UUID
