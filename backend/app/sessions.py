"""Server-side bearer sessions with absolute expiry and explicit revocation.

Session tokens are opaque, high-entropy values (``fws_`` + 32 random bytes) that
are returned to the client exactly once at login. Only their SHA-256 digest is
persisted, so the database never contains a usable bearer credential.
"""
from __future__ import annotations

import hashlib
import secrets
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta

from .database import connect, transaction
from .sync_service import iso_utc, parse_utc, utc_now

SESSION_TOKEN_PREFIX = "fws_"
SESSION_TOKEN_BYTES = 32
# Expired/revoked rows are retained briefly as an audit trail, then purged.
SESSION_RETENTION_SECONDS = 7 * 24 * 3600
LAST_SEEN_UPDATE_SECONDS = 60


@dataclass(frozen=True)
class Session:
    id: int
    profile_id: int | None
    is_admin: bool
    created_at: str
    expires_at: str


def new_session_token() -> str:
    return SESSION_TOKEN_PREFIX + secrets.token_urlsafe(SESSION_TOKEN_BYTES)


def hash_session_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(
    database_path,
    *,
    profile_id: int | None,
    is_admin: bool,
    ttl_seconds: int,
    now: datetime | None = None,
) -> tuple[str, Session]:
    if ttl_seconds <= 0:
        raise ValueError("session lifetime must be positive")
    if not is_admin and profile_id is None:
        raise ValueError("profile sessions require a profile_id")
    now = now or utc_now()
    created_at = iso_utc(now)
    expires_at = iso_utc(now + timedelta(seconds=ttl_seconds))
    token = new_session_token()
    cutoff = iso_utc(now - timedelta(seconds=SESSION_RETENTION_SECONDS))
    with transaction(database_path) as conn:
        conn.execute(
            "DELETE FROM auth_sessions WHERE expires_at <= ? OR (revoked_at IS NOT NULL AND revoked_at <= ?)",
            (cutoff, cutoff),
        )
        session_id = conn.execute(
            """INSERT INTO auth_sessions(token_hash,profile_id,is_admin,created_at,expires_at)
               VALUES (?,?,?,?,?)""",
            (hash_session_token(token), profile_id, 1 if is_admin else 0, created_at, expires_at),
        ).lastrowid
    return token, Session(session_id, profile_id, is_admin, created_at, expires_at)


def resolve_session(database_path, token: str, now: datetime | None = None) -> Session | None:
    """Return the live session for ``token`` or ``None`` when unknown/expired/revoked."""
    if not token or not token.startswith(SESSION_TOKEN_PREFIX):
        return None
    now = now or utc_now()
    conn = connect(database_path)
    try:
        row = conn.execute(
            "SELECT id,profile_id,is_admin,created_at,expires_at,revoked_at,last_seen_at "
            "FROM auth_sessions WHERE token_hash=?",
            (hash_session_token(token),),
        ).fetchone()
        if row is None or row["revoked_at"] is not None:
            return None
        expires = parse_utc(row["expires_at"])
        if expires is None or expires <= now:
            return None
        last_seen = parse_utc(row["last_seen_at"])
        if last_seen is None or (now - last_seen).total_seconds() >= LAST_SEEN_UPDATE_SECONDS:
            conn.execute(
                "UPDATE auth_sessions SET last_seen_at=? WHERE id=?",
                (iso_utc(now), row["id"]),
            )
        return Session(
            id=row["id"],
            profile_id=row["profile_id"],
            is_admin=bool(row["is_admin"]),
            created_at=row["created_at"],
            expires_at=row["expires_at"],
        )
    finally:
        conn.close()


def revoke_session(database_path, session_id: int, now: datetime | None = None) -> bool:
    now = now or utc_now()
    with transaction(database_path) as conn:
        changed = conn.execute(
            "UPDATE auth_sessions SET revoked_at=? WHERE id=? AND revoked_at IS NULL",
            (iso_utc(now), session_id),
        ).rowcount
    return changed == 1


def revoke_profile_sessions(conn: sqlite3.Connection, profile_id: int, now: datetime | None = None) -> int:
    """Revoke every session for a profile inside an existing transaction."""
    now = now or utc_now()
    return conn.execute(
        "UPDATE auth_sessions SET revoked_at=? WHERE profile_id=? AND revoked_at IS NULL",
        (iso_utc(now), profile_id),
    ).rowcount
