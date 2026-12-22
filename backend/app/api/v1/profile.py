from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from app.agents.registry import AgentRegistry
from app.api.deps import CurrentUser, SessionDep
from app.api.document_headers import JSON_SECURITY_HEADERS
from app.modules.cv_editing import (
    CvEditingService,
    EditorStateResponse,
    HistoryResponse,
    ProposalRequest,
    ProposalResponse,
    ProposalService,
    RestoreRequest,
    RestoreResponse,
    SaveRequest,
    SaveResponse,
    SnapshotDetailResponse,
)
from app.modules.runs.executor import RunExecutor
from app.profile.schema import Link
from app.profile.store import ProfileStore

router = APIRouter(prefix="/profile", tags=["profile"])


class PublicProfile(BaseModel):
    name: str
    headline: str
    location: str
    links: list[Link]
    synthetic: bool


def _service(request: Request) -> CvEditingService:
    service: CvEditingService = request.app.state.cv_editing
    return service


def _no_store(response: Response) -> None:
    for key, value in JSON_SECURITY_HEADERS.items():
        response.headers[key] = value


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
    return _service(request).state(user)


@router.put("", response_model=SaveResponse)
async def save_profile(
    request: Request, response: Response, body: SaveRequest, user: CurrentUser
) -> SaveResponse:
    """Save a draft over the profile file, if it is still `base_version`."""
    _no_store(response)
    version = await _service(request).save(user, body.base_version, body.draft)
    return SaveResponse(version=version)


@router.get("/history", response_model=HistoryResponse)
async def profile_history(
    request: Request, response: Response, user: CurrentUser
) -> HistoryResponse:
    """Every stored snapshot of the profile file, newest first."""
    _no_store(response)
    return HistoryResponse(history=_service(request).history_list(user))


@router.get("/history/{snapshot_id}", response_model=SnapshotDetailResponse)
async def profile_snapshot(
    snapshot_id: str, request: Request, response: Response, user: CurrentUser
) -> SnapshotDetailResponse:
    """One snapshot as a draft, with its before/after against the current profile."""
    _no_store(response)
    return _service(request).snapshot(user, snapshot_id)


@router.post("/restore", response_model=RestoreResponse)
async def restore_profile(
    request: Request, response: Response, body: RestoreRequest, user: CurrentUser
) -> RestoreResponse:
    """Save a snapshot as a new version of the profile file."""
    _no_store(response)
    version = await _service(request).restore(user, body.base_version, body.snapshot_id)
    return RestoreResponse(version=version)


@router.post("/proposals", status_code=202, response_model=ProposalResponse)
async def start_proposal(
    request: Request,
    response: Response,
    body: ProposalRequest,
    user: CurrentUser,
    session: SessionDep,
) -> ProposalResponse:
    """Start one cv-editor rewrite run in the administrator's hidden conversation."""
    _no_store(response)
    registry: AgentRegistry = request.app.state.agent_registry
    service = ProposalService(_service(request), session, registry)
    started = await service.start(user, body.target, body.instruction, body.base_version)
    await session.commit()
    executor: RunExecutor = request.app.state.run_executor
    executor.launch(started.run_id)
    return ProposalResponse(run_id=started.run_id, conversation_id=started.conversation_id)
