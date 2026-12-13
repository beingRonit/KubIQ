"""Bearer credential and server-side session authorization."""
from __future__ import annotations

import secrets
from dataclasses import dataclass

from fastapi import HTTPException

from .config import Settings
from .sessions import SESSION_TOKEN_PREFIX, resolve_session


@dataclass(frozen=True)
class Principal:
    profile_id: int | None
    is_admin: bool
    session_id: int | None = None
    expires_at: str | None = None


def _unauthorized(code: str = "UNAUTHORIZED", message: str = "Bearer authentication required.") -> HTTPException:
    return HTTPException(401, {"code": code, "message": message})


def static_principal(token: str, settings: Settings) -> Principal | None:
    """Resolve one of the operator-configured long-lived tokens, if it matches."""
    if not token:
        return None
    if settings.admin_token and secrets.compare_digest(token, settings.admin_token):
        return Principal(None, True)
    for candidate, profile_id in settings.profile_tokens.items():
        if secrets.compare_digest(token, candidate):
            return Principal(profile_id, False)
    return None


def authenticate(authorization: str | None, settings: Settings) -> Principal:
    if not authorization or not authorization.startswith("Bearer "):
        raise _unauthorized()
    token = authorization[7:].strip()
    if not token:
        raise _unauthorized()
    session = resolve_session(settings.database_path, token)
    if session is not None:
        return Principal(session.profile_id, session.is_admin, session.id, session.expires_at)
    if token.startswith(SESSION_TOKEN_PREFIX):
        raise _unauthorized("UNAUTHORIZED", "Session is invalid or expired.")
    if settings.static_bearer_allowed:
        principal = static_principal(token, settings)
        if principal is not None:
            return principal
        raise _unauthorized("UNAUTHORIZED", "Invalid credentials.")
    raise _unauthorized("SESSION_REQUIRED", "Sign in to obtain a session token.")


def authorize_profile(principal: Principal, requested_profile_id: int) -> int:
    if requested_profile_id <= 0:
        raise HTTPException(400, {"code": "INVALID_PROFILE", "message": "profile_id must be positive."})
    if not principal.is_admin and principal.profile_id != requested_profile_id:
        raise HTTPException(404, {"code": "NOT_FOUND", "message": "Profile not found."})
    return requested_profile_id
