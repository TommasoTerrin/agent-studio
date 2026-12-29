"""Profile editing: the HTTP-facing state, preview, save, history and restore (design decision 3).

The profile file stays the only source of truth; this module owns the per-app writer (one
``asyncio.Lock``) and the history folder, and never touches the database or credits.
"""

from app.modules.cv_editing.proposals import ProposalService
from app.modules.cv_editing.schemas import (
    ChangeView,
    EditorStateResponse,
    HistoryResponse,
    NewIdView,
    PreviewRequest,
    PreviewResponse,
    ProblemView,
    ProposalRequest,
    ProposalResponse,
    RestoreRequest,
    RestoreResponse,
    SaveRequest,
    SaveResponse,
    SnapshotDetailResponse,
    SnapshotView,
)
from app.modules.cv_editing.service import CvEditingService, require_editor

__all__ = [
    "ChangeView",
    "CvEditingService",
    "EditorStateResponse",
    "HistoryResponse",
    "NewIdView",
    "PreviewRequest",
    "PreviewResponse",
    "ProblemView",
    "ProposalRequest",
    "ProposalResponse",
    "ProposalService",
    "RestoreRequest",
    "RestoreResponse",
    "SaveRequest",
    "SaveResponse",
    "SnapshotDetailResponse",
    "SnapshotView",
    "require_editor",
]
