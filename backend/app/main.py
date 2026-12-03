from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI

from app.api.v1 import admin, auth, credits, health, system
from app.core.csrf import CsrfOriginMiddleware
from app.core.errors import register_error_handlers
from app.core.settings import Settings, get_settings
from app.core.telemetry import configure_telemetry
from app.db.session import create_engine, create_sessionmaker


def create_app(settings: Settings | None = None) -> FastAPI:
    """App factory. Run with `uvicorn app.main:create_app --factory`."""
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        try:
            yield
        finally:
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
    app.state.engine = create_engine(settings)  # lazy: no connection until first use
    app.state.sessionmaker = create_sessionmaker(app.state.engine)

    register_error_handlers(app)
    app.add_middleware(CsrfOriginMiddleware, app_base_url=settings.app_base_url)
    if settings.environment != "test":  # tests stay quiet and hermetic
        configure_telemetry(settings, app)

    api_v1 = APIRouter(prefix="/api/v1")
    api_v1.include_router(health.router)
    api_v1.include_router(auth.router)
    api_v1.include_router(admin.router)
    api_v1.include_router(credits.router)
    if settings.environment != "production":
        api_v1.include_router(system.router)
    app.include_router(api_v1)
    return app
