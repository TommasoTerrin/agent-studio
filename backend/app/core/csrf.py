"""CSRF protection: unsafe methods on /api/v1/ must come from the configured app origin."""

from urllib.parse import urlsplit

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import problem

UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
PROTECTED_PREFIX = "/api/v1/"


def _origin(url: str) -> str | None:
    parts = urlsplit(url)
    if not parts.scheme or not parts.netloc:
        return None
    return f"{parts.scheme}://{parts.netloc}".lower()


class CsrfOriginMiddleware:
    def __init__(self, app: ASGIApp, app_base_url: str) -> None:
        self.app = app
        self.allowed = _origin(app_base_url)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] == "http"
            and scope["method"] in UNSAFE_METHODS
            and scope["path"].startswith(PROTECTED_PREFIX)
            and not self._allowed(scope)
        ):
            response = problem(
                403, "csrf_failed", "Cross-site request rejected", "Origin check failed."
            )
            await response(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _allowed(self, scope: Scope) -> bool:
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        source = headers.get("origin") or headers.get("referer")
        if not source or self.allowed is None:
            return False
        return _origin(source) == self.allowed
