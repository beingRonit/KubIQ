"""Minimal read-only Gmail REST client and Google OAuth token helpers.

The project already depends on HTTPX, so Google APIs are accessed over REST
instead of adding the google-api-python-client dependency. Access tokens are
supplied per request; this module never persists or logs them.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import html
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timezone
from urllib.parse import quote, urlencode

import httpx

from .config import GMAIL_READONLY_SCOPE

GMAIL_API_BASE = "https://gmail.googleapis.com/gmail/v1"
GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_REVOKE_URL = "https://oauth2.googleapis.com/revoke"
BODY_TEXT_LIMIT = 200_000

_HTML_TAG = re.compile(r"<[^>]+>")
_WHITESPACE = re.compile(r"\s+")


class GmailError(RuntimeError):
    """Provider error with a stable public code; never carries email content."""

    def __init__(self, code: str, *, status_code: int | None = None, retryable: bool = False):
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.retryable = retryable


@dataclass(frozen=True)
class GmailMessage:
    message_id: str
    thread_id: str | None
    sender: str
    subject: str
    received_at: str
    body_text: str
    label_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class TokenResponse:
    access_token: str
    refresh_token: str | None
    expires_in: int
    scopes: tuple[str, ...]
    token_type: str = "Bearer"


def _post(url: str, data: dict[str, str], *, timeout: float = 20.0) -> httpx.Response:
    """Single HTTP seam so tests can stub Google token/revoke endpoints."""
    try:
        return httpx.post(url, data=data, timeout=timeout)
    except httpx.HTTPError:
        raise GmailError("OAUTH_UNAVAILABLE", retryable=True) from None


def _token_response(payload: dict, *, fallback_refresh: str | None = None) -> TokenResponse:
    access = payload.get("access_token")
    if not isinstance(access, str) or not access:
        raise GmailError("OAUTH_INVALID_RESPONSE", retryable=False)
    try:
        expires_in = int(payload.get("expires_in", 3600))
    except (TypeError, ValueError):
        expires_in = 3600
    scopes = tuple(part for part in str(payload.get("scope", "")).split() if part)
    refresh = payload.get("refresh_token")
    return TokenResponse(
        access_token=access,
        refresh_token=refresh if isinstance(refresh, str) and refresh else fallback_refresh,
        expires_in=max(0, expires_in),
        scopes=scopes,
        token_type=str(payload.get("token_type", "Bearer")),
    )


def create_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
    return verifier, challenge


def build_authorization_url(
    *,
    client_id: str,
    redirect_uri: str,
    state: str,
    scopes: tuple[str, ...],
    code_challenge: str,
) -> str:
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return GOOGLE_AUTH_URL + "?" + urlencode(params)


def exchange_code(
    *,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    code: str,
    code_verifier: str,
) -> TokenResponse:
    response = _post(
        GOOGLE_TOKEN_URL,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": code_verifier,
        },
    )
    if response.status_code == 400:
        try:
            error = str(response.json().get("error", ""))
        except ValueError:
            error = ""
        if error == "invalid_grant":
            raise GmailError("OAUTH_INVALID_GRANT", status_code=400, retryable=False)
        raise GmailError("OAUTH_EXCHANGE_FAILED", status_code=400, retryable=False)
    if response.status_code >= 500:
        raise GmailError("OAUTH_UNAVAILABLE", status_code=response.status_code, retryable=True)
    if response.status_code >= 400:
        raise GmailError("OAUTH_EXCHANGE_FAILED", status_code=response.status_code, retryable=False)
    try:
        payload = response.json()
    except ValueError:
        raise GmailError("OAUTH_INVALID_RESPONSE", retryable=True) from None
    return _token_response(payload)


def refresh_access_token(
    *, client_id: str, client_secret: str, refresh_token: str
) -> TokenResponse:
    response = _post(
        GOOGLE_TOKEN_URL,
        {
            "client_id": client_id,
            "client_secret": client_secret,
            "grant_type": "refresh_token",
            "refresh_token": refresh_token,
        },
    )
    if response.status_code == 400:
        try:
            error = str(response.json().get("error", ""))
        except ValueError:
            error = ""
        if error == "invalid_grant":
            raise GmailError("OAUTH_INVALID_GRANT", status_code=400, retryable=False)
        raise GmailError("OAUTH_REFRESH_FAILED", status_code=400, retryable=False)
    if response.status_code >= 500:
        raise GmailError("OAUTH_UNAVAILABLE", status_code=response.status_code, retryable=True)
    if response.status_code >= 400:
        raise GmailError("OAUTH_REFRESH_FAILED", status_code=response.status_code, retryable=False)
    try:
        payload = response.json()
    except ValueError:
        raise GmailError("OAUTH_INVALID_RESPONSE", retryable=True) from None
    return _token_response(payload, fallback_refresh=refresh_token)


def revoke_token(token: str) -> bool:
    if not token:
        return False
    response = _post(GOOGLE_REVOKE_URL, {"token": token})
    return response.status_code < 400


def _decode_part_data(data: str) -> str:
    padded = data + "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8", errors="replace")
    except (binascii.Error, ValueError, UnicodeError):
        return ""


def _html_to_text(markup: str) -> str:
    return _WHITESPACE.sub(" ", html.unescape(_HTML_TAG.sub(" ", markup))).strip()


def _collect_body(part: dict, plain: list[str], rich: list[str]) -> None:
    if not isinstance(part, dict) or part.get("filename"):
        return
    mime = str(part.get("mimeType", ""))
    data = (part.get("body") or {}).get("data")
    if data:
        if mime == "text/plain":
            plain.append(_decode_part_data(data))
        elif mime == "text/html":
            rich.append(_decode_part_data(data))
    for child in part.get("parts") or []:
        _collect_body(child, plain, rich)


def extract_body_text(payload: dict) -> str:
    plain: list[str] = []
    rich: list[str] = []
    _collect_body(payload, plain, rich)
    text = "\n".join(item for item in plain if item.strip())
    if not text.strip():
        text = _html_to_text("\n".join(rich))
    return text[:BODY_TEXT_LIMIT]


def parse_message(payload: dict) -> GmailMessage:
    message_id = str(payload.get("id", "")).strip()
    if not message_id:
        raise GmailError("INVALID_GMAIL_MESSAGE", retryable=False)
    headers = {
        str(item.get("name", "")).casefold(): str(item.get("value", ""))
        for item in (payload.get("payload") or {}).get("headers") or []
        if isinstance(item, dict)
    }
    raw_internal = payload.get("internalDate")
    try:
        milliseconds = int(raw_internal)
        received_at = datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        received_at = datetime.now(tz=timezone.utc).isoformat()
    label_ids = payload.get("labelIds") or []
    return GmailMessage(
        message_id=message_id,
        thread_id=payload.get("threadId"),
        sender=headers.get("from", ""),
        subject=headers.get("subject", ""),
        received_at=received_at,
        body_text=extract_body_text(payload.get("payload") or {}),
        label_ids=tuple(str(label) for label in label_ids if label),
    )


class HttpGmailClient:
    """Small wrapper over the read-only Gmail REST endpoints used by KubIQ."""

    def __init__(self, access_token: str, *, timeout: float = 20.0):
        if not access_token:
            raise GmailError("GMAIL_AUTH_FAILED", retryable=False)
        self._access_token = access_token
        self._timeout = timeout

    def _get(self, path: str, params: dict | None = None) -> dict:
        try:
            response = httpx.get(
                GMAIL_API_BASE + path,
                headers={"Authorization": f"Bearer {self._access_token}"},
                params=params or {},
                timeout=self._timeout,
            )
        except httpx.HTTPError:
            raise GmailError("GMAIL_UNAVAILABLE", retryable=True) from None
        if response.status_code == 401:
            raise GmailError("GMAIL_AUTH_FAILED", status_code=401, retryable=False)
        if response.status_code == 403:
            reason = ""
            try:
                body = response.json()
                errors = body.get("error", {}).get("errors", []) if isinstance(body, dict) else []
                reason = str((errors[0] or {}).get("reason", "")) if errors else ""
            except (ValueError, AttributeError):
                reason = ""
            if reason in {"rateLimitExceeded", "userRateLimitExceeded", "quotaExceeded"}:
                raise GmailError("GMAIL_RATE_LIMIT", status_code=403, retryable=True)
            raise GmailError("GMAIL_AUTH_FAILED", status_code=403, retryable=False)
        if response.status_code == 404:
            raise GmailError("GMAIL_NOT_FOUND", status_code=404, retryable=False)
        if response.status_code == 429:
            raise GmailError("GMAIL_RATE_LIMIT", status_code=429, retryable=True)
        if response.status_code >= 500:
            raise GmailError("GMAIL_UNAVAILABLE", status_code=response.status_code, retryable=True)
        if response.status_code >= 400:
            raise GmailError("GMAIL_REQUEST_FAILED", status_code=response.status_code, retryable=False)
        try:
            payload = response.json()
        except ValueError:
            raise GmailError("GMAIL_INVALID_RESPONSE", retryable=True) from None
        if not isinstance(payload, dict):
            raise GmailError("GMAIL_INVALID_RESPONSE", retryable=True)
        return payload

    def list_messages(self, query: str, *, page_token: str | None = None, max_results: int = 100) -> dict:
        params: dict[str, object] = {"maxResults": max(1, min(max_results, 500))}
        if query:
            params["q"] = query
        if page_token:
            params["pageToken"] = page_token
        return self._get("/users/me/messages", params)

    def get_message(self, message_id: str) -> GmailMessage:
        return parse_message(self._get(f"/users/me/messages/{quote(message_id, safe='')}", {"format": "full"}))

    def history_list(self, start_history_id: str, *, page_token: str | None = None, max_results: int = 100) -> dict:
        params: dict[str, object] = {"startHistoryId": start_history_id, "maxResults": max(1, min(max_results, 500))}
        if page_token:
            params["pageToken"] = page_token
        return self._get("/users/me/history", params)

    def list_labels(self) -> dict:
        return self._get("/users/me/labels")

    def get_profile(self) -> dict:
        return self._get("/users/me/profile")


def granted_readonly(scopes: tuple[str, ...]) -> bool:
    return GMAIL_READONLY_SCOPE in scopes
