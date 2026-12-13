"""Fixed-window request rate limiting keyed by client address and route class."""
from __future__ import annotations

import ipaddress
import math
import time
from typing import Callable

from starlette.responses import JSONResponse

UNLIMITED_PATHS = frozenset({"/health"})
AUTH_PATHS = frozenset({"/api/v1/auth/login"})
AUTH_PATH_PREFIXES = ("/api/v1/auth/gmail/callback",)
MAX_TRACKED_CLIENTS = 4096


def is_auth_path(path: str) -> bool:
    return path in AUTH_PATHS or any(path.startswith(prefix) for prefix in AUTH_PATH_PREFIXES)


class FixedWindowLimiter:
    """Counts requests per key inside a fixed window; clock is injectable for tests."""

    def __init__(self, limit: int, window_seconds: int, clock: Callable[[], float] = time.monotonic):
        if limit <= 0 or window_seconds <= 0:
            raise ValueError("limit and window must be positive")
        self.limit = limit
        self.window_seconds = window_seconds
        self.clock = clock
        self._windows: dict[str, tuple[float, int]] = {}

    def hit(self, key: str) -> tuple[bool, int]:
        now = self.clock()
        start, count = self._windows.get(key, (now, 0))
        if now - start >= self.window_seconds:
            start, count = now, 0
        count += 1
        self._windows[key] = (start, count)
        if len(self._windows) > MAX_TRACKED_CLIENTS:
            self._prune(now)
        if count <= self.limit:
            return True, 0
        retry_after = max(1, math.ceil(start + self.window_seconds - now))
        return False, retry_after

    def reset(self) -> None:
        self._windows.clear()

    def _prune(self, now: float) -> None:
        expired = [key for key, (start, _) in self._windows.items() if now - start >= self.window_seconds]
        for key in expired:
            self._windows.pop(key, None)


def client_address(scope: dict, trusted_proxies: tuple) -> str:
    """Return the caller address, honouring X-Forwarded-For only from trusted proxies."""
    client = scope.get("client")
    peer = client[0] if client else "unknown"
    if not trusted_proxies:
        return peer
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if not any(peer_ip in network for network in trusted_proxies):
        return peer
    forwarded: list[str] = []
    for name, value in scope.get("headers") or []:
        if name == b"x-forwarded-for":
            forwarded.extend(part.strip() for part in value.decode("latin-1").split(",") if part.strip())
    # The nearest trusted proxy appends the hop it saw last; earlier hops are
    # client-controlled and are therefore ignored.
    for candidate in reversed(forwarded):
        try:
            return str(ipaddress.ip_address(candidate))
        except ValueError:
            continue
    return peer


class RateLimitMiddleware:
    """Rejects requests that exceed the per-client budget with a sanitized 429."""

    def __init__(
        self,
        app,
        *,
        enabled: bool,
        requests: int,
        auth_requests: int,
        window_seconds: int,
        trusted_proxies: tuple[str, ...] = (),
        clock: Callable[[], float] | None = None,
    ):
        self.app = app
        self.enabled = enabled
        self.limiter = FixedWindowLimiter(requests, window_seconds, clock or time.monotonic)
        self.auth_limiter = FixedWindowLimiter(auth_requests, window_seconds, clock or time.monotonic)
        self.trusted = tuple(ipaddress.ip_network(value, strict=False) for value in trusted_proxies)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not self.enabled:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if scope.get("method") == "OPTIONS" or path in UNLIMITED_PATHS:
            await self.app(scope, receive, send)
            return
        limiter = self.auth_limiter if is_auth_path(path) else self.limiter
        allowed, retry_after = limiter.hit(client_address(scope, self.trusted))
        if allowed:
            await self.app(scope, receive, send)
            return
        response = JSONResponse(
            status_code=429,
            content={"error": {"code": "RATE_LIMITED", "message": "Too many requests. Try again later."}},
            headers={"Retry-After": str(retry_after)},
        )
        await response(scope, receive, send)
