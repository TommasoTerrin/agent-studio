"""No request content or tracker token leaves through telemetry or access logs."""

import logging
from typing import Any, cast

from fastapi import Request

from app.core.telemetry import (
    EXCLUDED_URLS,
    TrackerTokenFilter,
    redact_tracker_tokens,
    request_attributes,
)

TOKEN = "Zt0k3n-abcdefghijklmnopqrstuvwxyz0123456789_"


def test_endpoint_arguments_are_never_exported() -> None:
    attributes: dict[str, Any] = {
        "values": {"body": {"plan": {"exercises": [{"name": "Bench press"}]}}, "token": TOKEN},
        "errors": [
            {"loc": ("body", "description"), "type": "string_too_long", "input": "secret text"}
        ],
    }

    mapped = request_attributes(cast(Request, None), attributes)

    assert mapped == {"errors": [{"loc": ("body", "description"), "type": "string_too_long"}]}
    assert "secret text" not in repr(mapped)
    assert TOKEN not in repr(mapped)


def test_tracker_urls_are_not_traced() -> None:
    assert "/api/v1/public/.*" in EXCLUDED_URLS.split(",")


def test_tokens_are_redacted_from_paths() -> None:
    assert redact_tracker_tokens(f"/api/v1/public/workouts/{TOKEN}/session") == (
        "/api/v1/public/workouts/<token>/session"
    )
    assert redact_tracker_tokens(f"/w/{TOKEN}") == "/w/<token>"
    assert redact_tracker_tokens("/api/v1/workouts/insights") == "/api/v1/workouts/insights"


def test_access_log_record_is_redacted() -> None:
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "POST", f"/api/v1/public/workouts/{TOKEN}/session/sets", "1.1", 200),
        None,
    )

    assert TrackerTokenFilter().filter(record)

    assert TOKEN not in record.getMessage()
    assert "/api/v1/public/workouts/<token>/session/sets" in record.getMessage()
