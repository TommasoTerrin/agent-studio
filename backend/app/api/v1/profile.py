from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.profile import Profile
from app.profile.schema import Link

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
    profile: Profile = request.app.state.profile
    identity = profile.identity
    return PublicProfile(
        name=identity.name,
        headline=identity.headline,
        location=identity.contacts.location or "",
        links=profile.public_links(),
        synthetic=profile.metadata.synthetic,
    )
