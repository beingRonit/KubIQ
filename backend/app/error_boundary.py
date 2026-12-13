"""Terminal error boundary: log the failure, return a sanitized 500 response."""
from __future__ import annotations

import logging

from starlette.responses import JSONResponse


class ErrorBoundaryMiddleware:
    """Converts unhandled exceptions into a generic JSON error without details.

    The traceback is written to the server log only; clients never receive
    exception text, module paths, SQL, or request data.
    """

    def __init__(self, app, *, logger: logging.Logger | None = None):
        self.app = app
        self.logger = logger or logging.getLogger("kubiq.api")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def send_tracking(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, send_tracking)
        except Exception:
            self.logger.exception(
                "Unhandled error on %s %s", scope.get("method", "?"), scope.get("path", "?")
            )
            if started:
                raise
            response = JSONResponse(
                status_code=500,
                content={"error": {"code": "INTERNAL_ERROR", "message": "An unexpected server error occurred."}},
            )
            await response(scope, receive, send)
