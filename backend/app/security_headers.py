"""HTTP response security headers applied to every API response."""
from __future__ import annotations

from starlette.datastructures import MutableHeaders

BASE_CSP = "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
# The OAuth completion page is a static, self-contained HTML document with an
# inline style and a single inline postMessage script.
HTML_CSP = (
    "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
)

BASE_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "geolocation=(), microphone=(), camera=(), payment=(), usb=()",
}


def security_header_values(*, production: bool) -> dict[str, str]:
    values = dict(BASE_HEADERS)
    if production:
        values["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return values


class SecurityHeadersMiddleware:
    """Adds hardening headers without overriding values set by the route."""

    def __init__(self, app, *, production: bool = False):
        self.app = app
        self.values = security_header_values(production=production)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")

        async def send_with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in self.values.items():
                    headers.setdefault(name, value)
                content_type = headers.get("content-type", "").lower()
                # Local Swagger/ReDoc pages load their own assets; a strict CSP would break
                # them. They are disabled in production.
                if not (path.startswith("/docs") or path.startswith("/redoc")):
                    headers.setdefault(
                        "Content-Security-Policy",
                        HTML_CSP if content_type.startswith("text/html") else BASE_CSP,
                    )
                if path.startswith("/api/"):
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        await self.app(scope, receive, send_with_headers)
