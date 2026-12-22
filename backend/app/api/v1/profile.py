from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.api.deps import CurrentUser
from app.api.document_headers import JSON_SECURITY_HEADERS
from app.modules.cv_editing import (
    CvEditingService,
    EditorStateResponse,
    SaveRequest,
    SaveResponse,
)
from app.profile.schema import Link
from app.profile.store import ProfileStore

router = APIRouter(prefix="/profile", tags=["profile"])


class PublicProfile(BaseModel):
    name: str
    headline: str
    location: str
    links: list[Link]
    synthetic: bool


@router.get("/public")
async def public_profile(request: Request) -> PublicProfile:
    """Public card of the deployment's candidate. Never exposes experiences or evidence."""
    store: ProfileStore = request.app.state.profile_store
    profile = store.current.profile
    identity = profile.identity
    return PublicProfile(
        name=identity.name,
        headline=identity.headline,
        location=identity.contacts.location or "",
        links=profile.public_links(),
        synthetic=profile.metadata.synthetic,
    )


@router.get("/edit", response_model=EditorStateResponse)
async def edit_state(request: Request, user: CurrentUser) -> EditorStateResponse:
    """Editor state: the profile draft, access reason, version and snapshot history."""
    service: CvEditingService = request.app.state.cv_editing
    return service.state(user)


@router.put("", response_model=SaveResponse)
async def save_profile(
    request: Request, response: Response, body: SaveRequest, user: CurrentUser
) -> SaveResponse:
    """Save a draft over the profile file, if it is still `base_version`."""
    for key, value in JSON_SECURITY_HEADERS.items():
        response.headers[key] = value
    service: CvEditingService = request.app.state.cv_editing
    version = await service.save(user, body.base_version, body.draft)
    return SaveResponse(version=version)
