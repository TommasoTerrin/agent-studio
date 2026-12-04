from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.agents.prospect.profile import CandidateProfile, Link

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
    profile: CandidateProfile = request.app.state.profile
    c = profile.candidate
    return PublicProfile(
        name=c.name,
        headline=c.headline,
        location=c.location,
        links=c.links,
        synthetic=profile.metadata.synthetic,
    )
