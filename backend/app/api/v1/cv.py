from fastapi import APIRouter, Request, Response

from app.api.deps import CurrentUser
from app.api.document_headers import DOCUMENT_SECURITY_HEADERS
from app.core.errors import NotFoundError
from app.profile.cv import render_cv
from app.profile.store import ProfileStore

router = APIRouter(prefix="/cv", tags=["cv"])


@router.get("")
async def get_cv(request: Request, user: CurrentUser) -> Response:
    """The candidate's CV as a printable HTML document. Costs no credits and writes nothing.

    Registration is open and the CV of a private profile may show contact data, so that CV is
    served to administrators only; anyone else gets a plain 404. The CV of a synthetic or public
    profile (no phone, email or location) is served to every signed-in user.
    """
    store: ProfileStore = request.app.state.profile_store
    snapshot = store.current
    metadata = snapshot.profile.metadata
    visible_to_all = metadata.synthetic or metadata.public
    if not visible_to_all and user.role != "admin":
        raise NotFoundError()
    return Response(
        render_cv(snapshot.profile, snapshot.cv_assets, version=snapshot.version),
        media_type="text/html; charset=utf-8",
        headers=DOCUMENT_SECURITY_HEADERS,
    )
