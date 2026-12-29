from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.agents.cv_editor.definition import CvEditorAgent
from app.agents.registry import AgentRegistry
from app.agents.screening.definition import JobScreeningAgent
from app.agents.workout.definition import WorkoutAgent
from app.api.v1 import (
    admin,
    agents,
    artifacts,
    auth,
    conversations,
    credits,
    cv,
    health,
    profile,
    public_workouts,
    runs,
    system,
    workouts,
)
from app.core.csrf import CsrfOriginMiddleware
from app.core.errors import register_error_handlers
from app.core.settings import Settings, get_settings
from app.core.telemetry import configure_telemetry
from app.db.session import create_engine, create_sessionmaker
from app.modules.artifacts.storage import LocalArtifactStorage
from app.modules.cv_editing import CvEditingService
from app.modules.runs.executor import RunExecutor
from app.modules.runs.service import RunService
from app.profile.store import ProfileStore


def create_app(settings: Settings | None = None) -> FastAPI:
    """App factory. Run with `uvicorn app.main:create_app --factory`."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        async with app.state.sessionmaker() as session:
            await RunService(session, app.state.agent_registry).recover_interrupted()
        try:
            yield
        finally:
            await app.state.run_executor.shutdown()
            await app.state.engine.dispose()

    app = FastAPI(
        title="Agent Studio API",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
        # A redirect would expose the internal backend host in `Location`; unknown paths are 404.
        redirect_slashes=False,
    )
    app.state.settings = settings
    # Fail fast: a missing or invalid candidate profile stops startup with a clear message. The
    # store holds the snapshot (profile, evidence index, photo and badges) that every reader uses.
    app.state.profile_store = ProfileStore.load(settings.candidate_profile_path)
    # One writer (and lock) per app: edits, saves, restores and proposals all go through it.
    app.state.cv_editing = CvEditingService(
        app.state.profile_store, settings.profile_history_keep, settings.credits_cv_edit_cost
    )
    app.state.agent_registry = AgentRegistry()
    app.state.agent_registry.register(JobScreeningAgent(settings, app.state.profile_store))
    app.state.agent_registry.register(CvEditorAgent(settings, app.state.profile_store))
    app.state.agent_registry.register(WorkoutAgent(settings))
    app.state.engine = create_engine(settings)  # lazy: no connection until first use
    app.state.sessionmaker = create_sessionmaker(app.state.engine)
    app.state.artifact_storage = LocalArtifactStorage(settings.artifact_storage_dir)
    app.state.run_executor = RunExecutor(
        app.state.sessionmaker,
        app.state.agent_registry,
        app.state.artifact_storage,
        settings,
    )

    register_error_handlers(app)
    app.add_middleware(CsrfOriginMiddleware, app_base_url=settings.app_base_url)
    if settings.environment != "test":  # tests stay quiet and hermetic
        configure_telemetry(settings, app)

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(health.router)
    api_v1.include_router(auth.router)
    api_v1.include_router(admin.router)
    api_v1.include_router(credits.router)
    api_v1.include_router(profile.router)
    api_v1.include_router(agents.router)
    api_v1.include_router(conversations.router)
    api_v1.include_router(artifacts.router)
    api_v1.include_router(cv.router)
    api_v1.include_router(runs.router)
    api_v1.include_router(workouts.router)
    api_v1.include_router(public_workouts.router)
    if settings.environment != "production":
        api_v1.include_router(system.router)
    app.include_router(api_v1)
    return app
