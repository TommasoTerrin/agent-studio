from fastapi import APIRouter, Request, Response

from app.api.deps import CurrentUser
from app.api.document_headers import DOCUMENT_SECURITY_HEADERS
from app.core.errors import NotFoundError
from app.profile import Profile
from app.profile.cv import CvAssets, render_cv

router = APIRouter(prefix="/cv", tags=["cv"])


@router.get("")
async def get_cv(request: Request, user: CurrentUser) -> Response:
    """The candidate's CV as a printable HTML document. Costs no credits and writes nothing.

    Registration is open and the CV carries phone, email and photo, so the CV of a real
    (non-synthetic) profile is served to administrators only; anyone else gets a plain 404.
    """
    profile: Profile = request.app.state.profile
    if not profile.metadata.synthetic and user.role != "admin":
        raise NotFoundError()
    assets: CvAssets = request.app.state.cv_assets
    return Response(
        render_cv(profile, assets),
        media_type="text/html; charset=utf-8",
        headers=DOCUMENT_SECURITY_HEADERS,
    )
