import uuid
from datetime import datetime

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.api.deps import CurrentUser, SessionDep
from app.models.chat import Artifact
from app.modules.artifacts.service import ArtifactService

router = APIRouter(prefix="/artifacts", tags=["artifacts"])

# No scripts, plugins, forms, external connections or framing by other origins.
CONTENT_SECURITY_POLICY = (
    "default-src 'none'; script-src 'none'; style-src 'unsafe-inline'; img-src data:; "
    "font-src data:; connect-src 'none'; object-src 'none'; frame-ancestors 'self'; "
    "form-action 'none'; base-uri 'none'"
)

_SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "Cache-Control": "private, no-store",
}


class ArtifactOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    type: str
    title: str
    filename: str
    mime_type: str
    size_bytes: int
    sha256: str
    created_at: datetime

    @classmethod
    def of(cls, a: Artifact) -> "ArtifactOut":
        return cls(
            id=a.id,
            run_id=a.run_id,
            type=a.type,
            title=a.title,
            filename=a.filename,
            mime_type=a.mime_type,
            size_bytes=a.size_bytes,
            sha256=a.sha256,
            created_at=a.created_at,
        )


def _service(request: Request, session: SessionDep) -> ArtifactService:
    return ArtifactService(session, request.app.state.artifact_storage)


@router.get("/{artifact_id}")
async def get_artifact(
    artifact_id: uuid.UUID, request: Request, user: CurrentUser, session: SessionDep
) -> ArtifactOut:
    return ArtifactOut.of(await _service(request, session).get_owned(user.id, artifact_id))


@router.get("/{artifact_id}/content")
async def artifact_content(
    artifact_id: uuid.UUID, request: Request, user: CurrentUser, session: SessionDep
) -> Response:
    service = _service(request, session)
    artifact = await service.get_owned(user.id, artifact_id)
    body = await service.read(artifact)
    return Response(
        body, media_type=f"{artifact.mime_type}; charset=utf-8", headers=_SECURITY_HEADERS
    )


@router.get("/{artifact_id}/download")
async def artifact_download(
    artifact_id: uuid.UUID, request: Request, user: CurrentUser, session: SessionDep
) -> Response:
    service = _service(request, session)
    artifact = await service.get_owned(user.id, artifact_id)
    body = await service.read(artifact)
    headers = {
        **_SECURITY_HEADERS,
        "Content-Disposition": f'attachment; filename="{artifact.filename}"',
    }
    return Response(body, media_type=f"{artifact.mime_type}; charset=utf-8", headers=headers)
