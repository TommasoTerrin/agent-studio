"""Telemetry baseline: Logfire when a token is present, console logging otherwise.

No request content is ever exported: endpoint arguments (postings, workout descriptions, plans,
logged sets) are dropped, validation errors keep only their location and type, and tracker
tokens are kept out of traces and access logs.
"""

import logging
import re
from typing import Any, cast

import logfire
from fastapi import FastAPI, Request
from starlette.websockets import WebSocket

from app.core.settings import Settings

# Health probes keep traces readable; the anonymous tracker carries its credential in the path.
EXCLUDED_URLS = "/api/v1/health/.*,/api/v1/public/.*"
_TRACKER_TOKEN = re.compile(r"(/public/workouts/|/w/)[^/?#\s\"]+")


def redact_tracker_tokens(text: str) -> str:
    """Replace tracker tokens in a URL or log line with a fixed marker."""
    return _TRACKER_TOKEN.sub(r"\1<token>", text)


class TrackerTokenFilter(logging.Filter):
    """Redacts tracker tokens from access-log records (uvicorn passes the path as an argument)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                redact_tracker_tokens(arg) if isinstance(arg, str) else arg for arg in record.args
            )
        elif isinstance(record.msg, str):
            record.msg = redact_tracker_tokens(record.msg)
        return True


def request_attributes(
    _request: Request | WebSocket, attributes: dict[str, Any]
) -> dict[str, Any] | None:
    """Endpoint arguments are never exported; errors keep only where and why, not the input."""
    raw: list[Any] = list(attributes.get("errors") or [])
    errors: list[dict[str, Any]] = []
    for error in raw:
        if isinstance(error, dict):
            entry = cast(dict[str, Any], error)
            errors.append({"loc": entry.get("loc"), "type": entry.get("type")})
    return {"errors": errors}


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
    logging.getLogger("uvicorn.access").addFilter(TrackerTokenFilter())
    # Headers are never captured.
    logfire.instrument_fastapi(
        app,
        capture_headers=False,
        excluded_urls=EXCLUDED_URLS,
        request_attributes_mapper=request_attributes,
    )
    logfire.instrument_sqlalchemy(engine=app.state.engine.sync_engine)
