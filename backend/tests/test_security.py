"""Phase 10.1 security regression tests: sessions, CORS, headers, limits, errors."""
import logging
from datetime import timedelta

import pytest

from backend.app.config import Settings
from backend.app.database import connect
from backend.app.logging_utils import RedactingFilter, redact_text
from backend.app.main import create_app
from backend.app.rate_limit import FixedWindowLimiter, client_address
from backend.app.sessions import create_session, hash_session_token
from backend.app.sync_service import parse_utc, utc_now
from backend.tests.test_api import ASGIClient


def _settings(tmp_path, **overrides):
    values = dict(rate_limit_enabled=False)
    values.update(overrides)
    return Settings(tmp_path / "db.sqlite3", tmp_path / "metrics.json", "admin-secret", {}, **values)


def _client(tmp_path, **overrides):
    settings = _settings(tmp_path, **overrides)
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    first = client.post("/api/v1/profiles", headers=admin, json={"name": "One", "source_type": "sample"})
    second = client.post("/api/v1/profiles", headers=admin, json={"name": "Two", "source_type": "sample"})
    assert first.status_code == second.status_code == 201
    settings.profile_tokens.update({"profile-one": first.json()["id"], "profile-two": second.json()["id"]})
    return client, settings, first.json()["id"], second.json()["id"], admin


def _login(client, token):
    response = client.post("/api/v1/auth/login", json={"token": token})
    assert response.status_code == 200, response.text
    return response.json()


def test_login_issues_expiring_session_and_logout_revokes_it(tmp_path):
    client, settings, profile_id, _, _ = _client(tmp_path)
    body = _login(client, "profile-one")
    session_token = body["session_token"]
    assert session_token.startswith("fws_")
    assert body["token_type"] == "Bearer" and body["is_admin"] is False and body["profile_id"] == profile_id
    assert parse_utc(body["expires_at"]) - parse_utc(body["issued_at"]) == timedelta(seconds=settings.session_ttl_seconds)
    assert "profile-one" not in str(body)

    headers = {"Authorization": f"Bearer {session_token}"}
    assert client.get("/api/v1/profiles", headers=headers).status_code == 200
    session = client.get("/api/v1/auth/session", headers=headers).json()
    assert session == {"profile_id": profile_id, "is_admin": False, "session": True, "expires_at": body["expires_at"]}
    assert client.post("/api/v1/auth/logout", headers=headers).json() == {"revoked": True}
    # A revoked session cannot be replayed.
    assert client.get("/api/v1/profiles", headers=headers).status_code == 401
    assert client.get("/api/v1/profiles", headers=headers).json()["error"]["code"] == "UNAUTHORIZED"


def test_session_tokens_are_stored_only_as_hashes(tmp_path):
    client, settings, profile_id, _, _ = _client(tmp_path)
    token = _login(client, "profile-one")["session_token"]
    conn = connect(settings.database_path)
    try:
        row = conn.execute("SELECT token_hash,profile_id,is_admin,revoked_at FROM auth_sessions").fetchone()
    finally:
        conn.close()
    assert row["token_hash"] == hash_session_token(token)
    assert row["token_hash"] != token and row["profile_id"] == profile_id and row["is_admin"] == 0
    assert token.encode("utf-8") not in settings.database_path.read_bytes()


def test_expired_session_is_rejected(tmp_path):
    client, settings, profile_id, _, _ = _client(tmp_path)
    token, _ = create_session(
        settings.database_path,
        profile_id=profile_id,
        is_admin=False,
        ttl_seconds=60,
        now=utc_now() - timedelta(minutes=10),
    )
    response = client.get("/api/v1/profiles", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Session is invalid or expired."


def test_invalid_login_credentials_and_malformed_login_are_rejected(tmp_path):
    client, _, _, _, _ = _client(tmp_path)
    wrong = client.post("/api/v1/auth/login", json={"token": "not-configured"})
    assert wrong.status_code == 401 and wrong.json()["error"]["code"] == "UNAUTHORIZED"
    blank = client.post("/api/v1/auth/login", json={"token": "   "})
    assert blank.status_code == 422 and blank.json()["error"]["code"] == "INVALID_REQUEST"
    oversized = client.post("/api/v1/auth/login", json={"token": "x" * 5000})
    assert oversized.status_code == 422
    assert client.post("/api/v1/auth/logout").status_code == 401


def test_profile_deletion_invalidates_every_session(tmp_path):
    client, settings, profile_id, _, admin = _client(tmp_path)
    headers = {"Authorization": f"Bearer {_login(client, 'profile-one')['session_token']}"}
    assert client.get("/api/v1/profiles", headers=headers).status_code == 200
    assert client.delete(f"/api/v1/profiles/{profile_id}/data", headers=admin).status_code == 200
    assert client.get("/api/v1/profiles", headers=headers).status_code == 401
    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM auth_sessions WHERE profile_id=?", (profile_id,)).fetchone()[0] == 0
    finally:
        conn.close()
    # A stale configured token for the removed profile cannot mint a new session either.
    assert client.post("/api/v1/auth/login", json={"token": "profile-one"}).status_code == 401


def test_production_requires_sessions_and_explicit_cors(tmp_path):
    settings = _settings(
        tmp_path,
        environment="production",
        cors_origins=("https://kubiq.example",),
        cors_origins_explicit=True,
        rate_limit_enabled=True,
    )
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    assert client.get("/api/v1/profiles", headers=admin).status_code == 401
    assert client.get("/api/v1/profiles", headers=admin).json()["error"]["code"] == "SESSION_REQUIRED"
    session = _login(client, "admin-secret")
    assert session["is_admin"] is True
    assert client.get("/api/v1/profiles", headers={"Authorization": f"Bearer {session['session_token']}"}).status_code == 200
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404

    def legacy_failure():
        from fastapi import HTTPException

        raise HTTPException(400, "internal path /srv/secret")

    client.app.add_api_route("/api/v1/legacy", legacy_failure)
    legacy = client.get("/api/v1/legacy")
    assert legacy.status_code == 400
    assert legacy.json()["error"]["message"] == "Request failed."
    assert "secret" not in legacy.text

    with pytest.raises(ValueError):
        create_app(_settings(tmp_path, environment="production", rate_limit_enabled=True))


def test_production_disables_static_bearer_even_when_requested(tmp_path, monkeypatch):
    monkeypatch.setenv("KUBIQ_ENV", "production")
    monkeypatch.setenv("KUBIQ_ALLOW_STATIC_BEARER", "true")
    monkeypatch.setenv("KUBIQ_CORS_ORIGINS", "https://kubiq.example")
    from backend.app.config import load_settings

    loaded = load_settings()
    assert loaded.allow_static_bearer is False and loaded.production is True


def test_cors_allows_only_configured_origins(tmp_path):
    client, _, _, _, _ = _client(tmp_path, cors_origins=("http://localhost:5173",))
    allowed = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert allowed.headers.get("access-control-allow-origin") == "http://localhost:5173"
    blocked = client.get("/health", headers={"Origin": "http://evil.example"})
    assert blocked.headers.get("access-control-allow-origin") is None


def test_security_headers_and_no_store_are_applied(tmp_path):
    client, _, _, _, _ = _client(tmp_path)
    health = client.get("/health")
    assert health.headers["x-content-type-options"] == "nosniff"
    assert health.headers["x-frame-options"] == "DENY"
    assert health.headers["referrer-policy"] == "no-referrer"
    assert "frame-ancestors 'none'" in health.headers["content-security-policy"]
    assert "permissions-policy" in health.headers
    unauthorized = client.get("/api/v1/profiles")
    assert unauthorized.status_code == 401
    assert unauthorized.headers["cache-control"] == "no-store"
    assert unauthorized.headers["x-content-type-options"] == "nosniff"


def test_rate_limit_returns_retry_after_and_skips_health(tmp_path):
    # Two profile creations also consume the general bucket (limit 3).
    client, _, _, _, admin = _client(tmp_path, rate_limit_enabled=True, rate_limit_requests=3)
    first = client.get("/api/v1/profiles", headers=admin)
    limited = client.get("/api/v1/profiles", headers=admin)
    assert first.status_code == 200
    assert limited.status_code == 429
    assert limited.json()["error"]["code"] == "RATE_LIMITED"
    assert int(limited.headers["retry-after"]) >= 1
    assert limited.headers["x-content-type-options"] == "nosniff"
    for _ in range(5):
        assert client.get("/health").status_code == 200


def test_login_has_a_stricter_budget(tmp_path):
    client, _, _, _, _ = _client(tmp_path, rate_limit_enabled=True, rate_limit_requests=500, auth_rate_limit_requests=2)
    assert client.post("/api/v1/auth/login", json={"token": "profile-one"}).status_code == 200
    assert client.post("/api/v1/auth/login", json={"token": "profile-one"}).status_code == 200
    blocked = client.post("/api/v1/auth/login", json={"token": "profile-one"})
    assert blocked.status_code == 429
    assert int(blocked.headers["retry-after"]) >= 1


def test_unhandled_errors_are_sanitized(tmp_path):
    client, _, _, _, _ = _client(tmp_path)

    def boom():
        raise RuntimeError("SECRET internal detail /srv/app/main.py line 42")

    client.app.add_api_route("/api/v1/boom", boom)
    response = client.get("/api/v1/boom")
    assert response.status_code == 500
    assert response.json() == {"error": {"code": "INTERNAL_ERROR", "message": "An unexpected server error occurred."}}
    assert "SECRET" not in response.text and "Traceback" not in response.text and "main.py" not in response.text
    assert response.headers["x-content-type-options"] == "nosniff"


def test_cross_profile_sessions_are_confined(tmp_path):
    client, _, profile_id, other_profile, _ = _client(tmp_path)
    headers = {"Authorization": f"Bearer {_login(client, 'profile-one')['session_token']}"}
    for path in (
        f"/api/v1/transactions?profile_id={other_profile}",
        f"/api/v1/summary?profile_id={other_profile}&month=2025-01",
        f"/api/v1/analytics?profile_id={other_profile}",
        f"/api/v1/ingestion-runs?profile_id={other_profile}",
        f"/api/v1/export/transactions.csv?profile_id={other_profile}",
        f"/api/v1/auth/gmail/status?profile_id={other_profile}",
    ):
        response = client.get(path, headers=headers)
        assert response.status_code == 404, path
        assert response.json()["error"]["code"] == "NOT_FOUND"
    assert client.delete(f"/api/v1/profiles/{other_profile}/data", headers=headers).status_code == 404
    assert client.patch(
        f"/api/v1/transactions/1?profile_id={other_profile}",
        headers=headers,
        json={"category": "Food"},
    ).status_code == 404
    # Admin sessions still see both profiles.
    admin_session = {"Authorization": f"Bearer {_login(client, 'admin-secret')['session_token']}"}
    listing = client.get("/api/v1/profiles", headers=admin_session).json()
    assert {item["id"] for item in listing["items"]} == {profile_id, other_profile}


def test_oauth_state_expiry_is_enforced(tmp_path):
    client, settings, profile_id, _, _ = _client(
        tmp_path,
        gmail_enabled=True,
        google_client_id="client-id",
        google_client_secret="client-secret",
        google_redirect_uri="http://localhost:8000/api/v1/auth/gmail/callback",
        token_encryption_key="unit-test-encryption-key",
        gmail_sender_allowlist=("bank.example",),
    )
    headers = {"Authorization": f"Bearer {_login(client, 'profile-one')['session_token']}"}
    started = client.get("/api/v1/auth/gmail/start", headers=headers, params={"profile_id": profile_id})
    assert started.status_code == 200
    state = started.json()["state"]
    conn = connect(settings.database_path)
    try:
        conn.execute("UPDATE gmail_oauth_states SET expires_at=? WHERE state=?", ("2020-01-01T00:00:00Z", state))
    finally:
        conn.close()
    expired = client.get("/api/v1/auth/gmail/callback", params={"state": state, "code": "authorization-code"})
    assert expired.status_code == 400
    assert "authorization-code" not in expired.text and state not in expired.text
    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT used_at FROM gmail_oauth_states WHERE state=?", (state,)).fetchone()["used_at"] is None
    finally:
        conn.close()


def test_sensitive_values_are_redacted_from_log_records():
    assert redact_text("GET /callback?state=abc123&code=secret-code HTTP/1.1") == (
        "GET /callback?state=[REDACTED]&code=[REDACTED] HTTP/1.1"
    )
    assert redact_text("Authorization: Bearer fws_abcdef123456") == "Authorization: Bearer [REDACTED]"
    record = logging.LogRecord(
        "uvicorn.access",
        logging.INFO,
        __file__,
        1,
        '%s - "%s %s HTTP/%s" %d',
        ("127.0.0.1:5000", "GET", "/api/v1/auth/gmail/callback?state=abc&code=super-secret", "1.1", 400),
        None,
    )
    RedactingFilter().filter(record)
    message = record.getMessage()
    assert "super-secret" not in message and "state=abc" not in message
    assert "code=[REDACTED]" in message


def test_trusted_proxy_header_is_only_used_for_trusted_peers():
    scope = {
        "client": ("10.1.2.3", 5000),
        "headers": [(b"x-forwarded-for", b"9.9.9.9, 203.0.113.7")],
    }
    import ipaddress

    trusted = (ipaddress.ip_network("10.0.0.0/8"),)
    assert client_address(scope, trusted) == "203.0.113.7"
    assert client_address(scope, ()) == "10.1.2.3"
    assert client_address(scope, (ipaddress.ip_network("192.168.0.0/16"),)) == "10.1.2.3"
    spoofed = {"client": ("203.0.113.7", 5000), "headers": [(b"x-forwarded-for", b"1.2.3.4")]}
    assert client_address(spoofed, trusted) == "203.0.113.7"


def test_rate_limiter_window_and_reset_behaviour():
    now = [0.0]
    limiter = FixedWindowLimiter(2, 10, clock=lambda: now[0])
    assert limiter.hit("client") == (True, 0)
    assert limiter.hit("client") == (True, 0)
    blocked, retry_after = limiter.hit("client")
    assert blocked is False and retry_after == 10
    now[0] = 10.0
    assert limiter.hit("client") == (True, 0)
    limiter.reset()
    assert limiter.hit("other") == (True, 0)
