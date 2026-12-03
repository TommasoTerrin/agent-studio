"""Telemetry baseline: Logfire when a token is present, console logging otherwise."""

import logging

import logfire
from fastapi import FastAPI

from app.core.settings import Settings


def configure_telemetry(settings: Settings, app: FastAPI) -> None:
    token = settings.logfire_token.get_secret_value() if settings.logfire_token else None
    logfire.configure(
        send_to_logfire="if-token-present",
        token=token,
        service_name=settings.logfire_service_name,
        environment=settings.environment,
    )
    logging.basicConfig(
        level=settings.log_level.upper(),
        handlers=[logfire.LogfireLoggingHandler()],
        force=True,
    )
    # Health probes are excluded to keep traces readable; headers are never captured.
    logfire.instrument_fastapi(app, capture_headers=False, excluded_urls="/api/v1/health/.*")
    logfire.instrument_sqlalchemy(engine=app.state.engine.sync_engine)
