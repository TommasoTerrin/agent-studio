"""RFC 9457 problem+json error handling."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)

PROBLEM_JSON = "application/problem+json"


class ProblemResponse(JSONResponse):
    media_type = PROBLEM_JSON


class AppError(Exception):
    """Domain error mapped to a problem+json response; `extra` fields are added to the body."""

    def __init__(
        self, code: str, status: int, title: str, detail: str | None = None, **extra: Any
    ) -> None:
        super().__init__(title)
        self.code = code
        self.status = status
        self.title = title
        self.detail = detail
        self.extra = extra


class NotFoundError(AppError):
    def __init__(
        self, code: str = "not_found", title: str = "Not found", detail: str | None = None
    ) -> None:
        super().__init__(code, 404, title, detail)


def problem(
    status: int,
    code: str,
    title: str,
    detail: str | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> ProblemResponse:
    body: dict[str, Any] = {
        "type": f"urn:agent-studio:problem:{code}",
        "title": title,
        "status": status,
        "code": code,
    }
    if detail is not None:
        body["detail"] = detail
    body.update(extra)
    return ProblemResponse(body, status_code=status, headers=headers)


_HTTP_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    429: "rate_limited",
}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> ProblemResponse:  # pyright: ignore[reportUnusedFunction]
        return problem(exc.status, exc.code, exc.title, exc.detail, **exc.extra)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> ProblemResponse:  # pyright: ignore[reportUnusedFunction]
        # Only location/message/type: never echo the submitted input (it may be sensitive).
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return problem(422, "validation_error", "Request validation failed", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> ProblemResponse:  # pyright: ignore[reportUnusedFunction]
        code = _HTTP_CODES.get(exc.status_code, "http_error")
        title = "Not found" if exc.status_code == 404 else str(exc.detail)
        return problem(exc.status_code, code, title, headers=dict(exc.headers or {}))

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> ProblemResponse:  # pyright: ignore[reportUnusedFunction]
        logger.error("Unhandled exception", exc_info=exc)
        return problem(500, "internal_error", "Internal server error")
