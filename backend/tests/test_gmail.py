import sqlite3

import pytest

from backend.app import gmail_client, gmail_service
from backend.app.config import GMAIL_READONLY_SCOPE, Settings
from backend.app.database import connect, transaction
from backend.app.gmail_client import GmailError, GmailMessage, TokenResponse
from backend.app.gmail_crypto import decrypt_token, encrypt_token
from backend.app.gmail_filters import (
    FILTERED_LABEL,
    FILTERED_SENDER,
    FILTERED_SECURITY,
    FILTER_CONFIG_MISSING,
    GmailFilterConfig,
    evaluate,
)
from backend.app.main import create_app
from backend.app.email_processing_adapter import process_raw_email
from backend.tests.test_api import ASGIClient

ALLOWED_BODY = "INR 350.00 debited at Sample Cafe on 2025-03-10 Ref: UIEMAIL001"


def _settings(tmp_path, **overrides):
    values = dict(
        gmail_enabled=True,
        google_client_id="client-id",
        google_client_secret="client-secret",
        google_redirect_uri="http://localhost:8000/api/v1/auth/gmail/callback",
        token_encryption_key="unit-test-encryption-key",
        gmail_sender_allowlist=("bank.example",),
        gmail_labels=(),
    )
    values.update(overrides)
    return Settings(tmp_path / "db.sqlite3", tmp_path / "metrics.json", "admin-secret", {}, **values)


def _client(tmp_path, **overrides):
    settings = _settings(tmp_path, **overrides)
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    created = client.post("/api/v1/profiles", headers=admin, json={"name": "Gmail profile", "source_type": "gmail"})
    assert created.status_code == 201
    settings.profile_tokens.update({"gmail-token": created.json()["id"]})
    return client, settings, created.json()["id"], admin


def _message(
    message_id,
    *,
    sender="Alerts <alerts@bank.example>",
    subject="Debit alert",
    body=ALLOWED_BODY,
    received="2025-03-10T10:00:00+00:00",
    labels=("Label_fin",),
):
    return GmailMessage(message_id, "thread-" + message_id, sender, subject, received, body, tuple(labels))


def _connect(settings, profile_id, *, history_id=None, refresh="refresh-token", access="access-token", status="CONNECTED"):
    with transaction(settings.database_path) as conn:
        conn.execute(
            """INSERT INTO gmail_connections(
                   profile_id, account_email, encrypted_refresh_token, encrypted_access_token,
                   access_token_expires_at, scopes, history_id, status)
               VALUES (?,?,?,?,?,?,?,?)""",
            (
                profile_id,
                "owner@example.com",
                encrypt_token(refresh, settings.token_encryption_key) if refresh else None,
                encrypt_token(access, settings.token_encryption_key) if access else None,
                "2099-01-01T00:00:00Z" if access else None,
                GMAIL_READONLY_SCOPE,
                history_id,
                status,
            ),
        )


class FakeGmailClient:
    def __init__(self, messages, *, list_pages=None, history_pages=None, labels=None, profile=None):
        self.messages = {message.message_id: message for message in messages}
        self.list_pages = list_pages or [{
            "historyId": "H1",
            "messages": [{"id": message.message_id} for message in messages],
        }]
        self.history_pages = history_pages or {}
        self.labels = labels or {"labels": [{"id": "Label_fin", "name": "Finance"}]}
        self.profile = profile or {"emailAddress": "owner@example.com", "historyId": "H1"}
        self.calls = []

    def list_messages(self, query, *, page_token=None, max_results=100):
        self.calls.append(("list", query, page_token))
        return self.list_pages[int(page_token or 0)]

    def get_message(self, message_id):
        self.calls.append(("get", message_id))
        return self.messages[message_id]

    def history_list(self, start_history_id, *, page_token=None, max_results=100):
        self.calls.append(("history", start_history_id, page_token))
        pages = self.history_pages.get(start_history_id)
        if pages is None:
            raise GmailError("GMAIL_NOT_FOUND", status_code=404)
        return pages[int(page_token or 0)]

    def list_labels(self):
        return self.labels

    def get_profile(self):
        return self.profile


def test_gmail_disabled_by_default_and_status_is_safe(tmp_path):
    settings = Settings(tmp_path / "db.sqlite3", tmp_path / "metrics.json", "admin-secret", {})
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    profile_id = client.post("/api/v1/profiles", headers=admin, json={"name": "P", "source_type": "gmail"}).json()["id"]
    settings.profile_tokens.update({"gmail-token": profile_id})
    headers = {"Authorization": "Bearer gmail-token"}

    assert client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).status_code == 501
    assert client.get("/api/v1/auth/gmail/start", headers=headers, params={"profile_id": profile_id}).status_code == 501
    assert client.post("/api/v1/import/mbox").status_code == 501
    status = client.get("/api/v1/auth/gmail/status", headers=headers, params={"profile_id": profile_id})
    assert status.status_code == 200
    assert status.json()["enabled"] is False
    assert status.json()["configured"] is False
    assert status.json()["connected"] is False


def test_gmail_enabled_without_secrets_fails_closed(tmp_path):
    client, _, profile_id, _ = _client(tmp_path, google_client_secret=None, token_encryption_key=None)
    headers = {"Authorization": "Bearer gmail-token"}
    status = client.get("/api/v1/auth/gmail/status", headers=headers, params={"profile_id": profile_id}).json()
    assert status["enabled"] is True and status["configured"] is False
    assert "GOOGLE_CLIENT_SECRET" in status["missing"]
    assert "KUBIQ_TOKEN_ENCRYPTION_KEY" in status["missing"]
    assert client.get("/api/v1/auth/gmail/start", headers=headers, params={"profile_id": profile_id}).status_code == 503
    assert client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).status_code == 503


def test_oauth_state_is_single_use_and_tokens_are_encrypted(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    monkeypatch.setattr(
        gmail_service,
        "exchange_code",
        lambda **kwargs: TokenResponse("access-token", "refresh-token", 3600, (GMAIL_READONLY_SCOPE,)),
    )
    monkeypatch.setattr(
        gmail_service,
        "build_gmail_client",
        lambda settings, token: FakeGmailClient([]),
    )

    start = client.get("/api/v1/auth/gmail/start", headers=headers, params={"profile_id": profile_id})
    assert start.status_code == 200
    assert GMAIL_READONLY_SCOPE.replace(":", "%3A").replace("/", "%2F") in start.json()["authorization_url"]
    assert "code_challenge_method=S256" in start.json()["authorization_url"]
    state = start.json()["state"]

    assert client.get("/api/v1/auth/gmail/callback", params={"state": "not-a-state", "code": "c"}).status_code == 400
    callback = client.get("/api/v1/auth/gmail/callback", params={"state": state, "code": "code-1"})
    assert callback.status_code == 200
    assert "refresh-token" not in callback.text
    assert "access-token" not in callback.text

    replay = client.get("/api/v1/auth/gmail/callback", params={"state": state, "code": "code-1"})
    assert replay.status_code == 400

    status = client.get("/api/v1/auth/gmail/status", headers=headers, params={"profile_id": profile_id})
    assert status.status_code == 200
    body = status.json()
    assert body["connected"] is True and body["account_email"] == "owner@example.com"
    assert body["scopes"] == [GMAIL_READONLY_SCOPE]
    assert "refresh-token" not in status.text and "access-token" not in status.text

    conn = connect(settings.database_path)
    try:
        row = conn.execute("SELECT encrypted_refresh_token,encrypted_access_token FROM gmail_connections WHERE profile_id=?", (profile_id,)).fetchone()
    finally:
        conn.close()
    assert row["encrypted_refresh_token"] != "refresh-token"
    assert decrypt_token(row["encrypted_refresh_token"], settings.token_encryption_key) == "refresh-token"
    assert decrypt_token(row["encrypted_access_token"], settings.token_encryption_key) == "access-token"


def test_oauth_denial_and_missing_scope_are_rejected(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}

    denied_state = client.get("/api/v1/auth/gmail/start", headers=headers, params={"profile_id": profile_id}).json()["state"]
    denied = client.get("/api/v1/auth/gmail/callback", params={"state": denied_state, "error": "access_denied"})
    assert denied.status_code == 400

    monkeypatch.setattr(
        gmail_service,
        "exchange_code",
        lambda **kwargs: TokenResponse("access-token", "refresh-token", 3600, ("https://www.googleapis.com/auth/gmail.metadata",)),
    )
    state = client.get("/api/v1/auth/gmail/start", headers=headers, params={"profile_id": profile_id}).json()["state"]
    missing = client.get("/api/v1/auth/gmail/callback", params={"state": state, "code": "code-1"})
    assert missing.status_code == 403
    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM gmail_connections").fetchone()[0] == 0
    finally:
        conn.close()


def test_filters_enforce_allowlist_labels_dates_and_security():
    config = GmailFilterConfig(sender_allowlist=("bank.example",), from_date="2025-01-01")
    assert evaluate(_message("m1"), config).allowed
    assert evaluate(_message("m2", sender="Alerts <alerts@other.test>"), config).reason == FILTERED_SENDER
    assert evaluate(_message("m3", body="Your OTP 123456 is valid for 10 minutes."), config).reason == FILTERED_SECURITY
    assert evaluate(_message("m4", received="2024-12-31T10:00:00+00:00"), config).reason == "FILTERED_DATE"
    assert evaluate(_message("m5"), GmailFilterConfig()).reason == FILTER_CONFIG_MISSING

    labels = GmailFilterConfig(label_names=("Finance",), allowed_label_ids=frozenset({"Label_fin"}))
    assert evaluate(_message("m6", labels=("Label_fin",)), labels).allowed
    assert evaluate(_message("m7", labels=("Label_other",)), labels).reason == FILTERED_LABEL

    exact = GmailFilterConfig(sender_allowlist=("owner@bank.example",))
    assert evaluate(_message("m8", sender="Owner <owner@bank.example>"), exact).allowed
    assert evaluate(_message("m9", sender="Other <other@bank.example>"), exact).reason == FILTERED_SENDER


def test_initial_sync_persists_metadata_only_and_counts_filters(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id)
    fake = FakeGmailClient([
        _message("m-allowed"),
        _message("m-otp", subject="Your one-time password", body="OTP 123456 is valid for 10 minutes."),
        _message("m-sender", sender="Promo <promo@evil.test>"),
    ])
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: fake)

    response = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id})
    assert response.status_code == 200
    body = response.json()
    assert body["source_type"] == "gmail"
    assert body["emails_seen"] == 3
    assert body["emails_skipped_filter"] == 1
    assert body["emails_skipped_otp"] == 1
    assert body["transactions_created"] == 1
    assert body["mode"] == "initial"

    conn = connect(settings.database_path)
    try:
        email_row = conn.execute("SELECT body_text,processing_status FROM emails WHERE profile_id=? AND source_message_id='m-allowed'", (profile_id,)).fetchone()
        assert email_row["body_text"] is None
        txn = conn.execute("SELECT amount_paise,currency FROM transactions WHERE profile_id=?", (profile_id,)).fetchone()
        assert tuple(txn) == (35000, "INR")
        cursor = conn.execute("SELECT history_id,status FROM gmail_connections WHERE profile_id=?", (profile_id,)).fetchone()
        assert tuple(cursor) == ("H1", "CONNECTED")
        assert conn.execute("SELECT COUNT(*) FROM emails WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
    finally:
        conn.close()


def test_all_filtered_sync_completes_without_writing_transactions(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id)
    fake = FakeGmailClient([_message("m-sender", sender="Promo <promo@evil.test>")])
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: fake)

    response = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "COMPLETED"
    assert body["transactions_created"] == 0
    assert body["emails_skipped_filter"] == 1
    assert body["emails_seen"] == 1

    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM emails WHERE profile_id=?", (profile_id,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (profile_id,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM ingestion_runs WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
    finally:
        conn.close()


def test_incremental_sync_advances_cursor_and_skips_duplicates(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id, history_id="H1")
    page = {
        "historyId": "H2",
        "history": [{"messagesAdded": [{"message": {"id": "m1"}}]}],
    }
    fake = FakeGmailClient(
        [_message("m1")],
        history_pages={"H1": [page], "H2": [page]},
    )
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: fake)

    first = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).json()
    assert first["mode"] == "incremental"
    assert first["transactions_created"] == 1
    second = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).json()
    assert second["emails_skipped_duplicate"] == 1
    assert second["transactions_created"] == 0

    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT history_id FROM gmail_connections WHERE profile_id=?", (profile_id,)).fetchone()[0] == "H2"
        assert conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
    finally:
        conn.close()


def test_expired_history_falls_back_to_full_resync(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id, history_id="EXPIRED")
    fake = FakeGmailClient([_message("m1")], history_pages={})
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: fake)

    body = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).json()
    assert body["mode"] == "resync"
    assert body["transactions_created"] == 1
    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT history_id FROM gmail_connections WHERE profile_id=?", (profile_id,)).fetchone()[0] == "H1"
    finally:
        conn.close()


def test_idempotency_conflict_is_rejected_without_overwrite(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id)
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: FakeGmailClient([_message("m1")]))
    assert client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).status_code == 200

    with transaction(settings.database_path) as conn:
        conn.execute("UPDATE gmail_connections SET history_id=NULL WHERE profile_id=?", (profile_id,))
    changed = _message("m1", body=ALLOWED_BODY.replace("350.00", "999.00"))
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: FakeGmailClient([changed]))
    response = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id})
    assert response.status_code == 200
    body = response.json()
    assert body["emails_rejected"] == 1
    assert body["last_error_code"] == "IDEMPOTENCY_CONFLICT"
    assert body["transactions_created"] == 0
    conn = connect(settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
    finally:
        conn.close()


def test_label_filter_uses_resolved_label_ids(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path, gmail_sender_allowlist=(), gmail_labels=("Finance",))
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id)
    fake = FakeGmailClient([
        _message("m-fin", labels=("Label_fin",)),
        _message("m-other", labels=("Label_other",)),
    ])
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: fake)

    body = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).json()
    assert body["transactions_created"] == 1
    assert body["emails_skipped_filter"] == 1
    assert any("label:Finance" in call[1] for call in fake.calls if call[0] == "list")


def test_retry_replays_from_gmail_source_and_rechecks_filters(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id)
    fake = FakeGmailClient([_message("m1")])
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: fake)

    def boom(raw):
        raise RuntimeError("forced email-processing failure")

    monkeypatch.setattr(gmail_service, "process_raw_email", boom)
    first = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).json()
    assert first["emails_retryable"] == 1
    run_id = first["run_id"]

    monkeypatch.setattr(gmail_service, "process_raw_email", process_raw_email)
    retry = client.post(
        "/api/v1/ingestion-runs/{}/retry".format(run_id),
        headers=headers,
        json={"profile_id": profile_id, "force": True},
    )
    assert retry.status_code == 200
    assert retry.json()["transactions_created"] == 1

    def deny(message, config):
        from backend.app.gmail_filters import FilterDecision
        return FilterDecision(False, "FILTERED_SENDER")

    monkeypatch.setattr(gmail_service, "process_raw_email", boom)
    second_fake = FakeGmailClient([_message("m2")])
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: second_fake)
    run2 = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id}).json()
    assert run2["emails_retryable"] == 1
    monkeypatch.setattr(gmail_service, "evaluate", deny)
    retry_denied = client.post(
        "/api/v1/ingestion-runs/{}/retry".format(run2["run_id"]),
        headers=headers,
        json={"profile_id": profile_id, "force": True},
    )
    assert retry_denied.status_code == 200
    conn = connect(settings.database_path)
    try:
        skipped = conn.execute(
            "SELECT processing_status,retryable,last_error_code FROM emails WHERE profile_id=? AND source_message_id='m2'",
            (profile_id,),
        ).fetchone()
    finally:
        conn.close()
    assert tuple(skipped) == ("SKIPPED", 0, "FILTERED_SENDER")


def test_disconnect_clears_tokens_and_blocks_sync(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer gmail-token"}
    _connect(settings, profile_id)
    monkeypatch.setattr(gmail_service, "revoke_token", lambda token: True)
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: FakeGmailClient([_message("m1")]))

    result = client.post("/api/v1/auth/gmail/disconnect", headers=headers, params={"profile_id": profile_id})
    assert result.status_code == 200
    assert result.json() == {"profile_id": profile_id, "connected": False, "revoked": True, "tokens_deleted": True}

    conn = connect(settings.database_path)
    try:
        row = conn.execute(
            "SELECT encrypted_refresh_token,encrypted_access_token,history_id,status FROM gmail_connections WHERE profile_id=?",
            (profile_id,),
        ).fetchone()
    finally:
        conn.close()
    assert tuple(row) == (None, None, None, "REVOKED")
    blocked = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "GMAIL_NOT_CONNECTED"


def test_gmail_profile_isolation(tmp_path, monkeypatch):
    client, settings, profile_id, _ = _client(tmp_path)
    admin = {"Authorization": "Bearer admin-secret"}
    other = client.post("/api/v1/profiles", headers=admin, json={"name": "Other", "source_type": "gmail"}).json()["id"]
    settings.profile_tokens.update({"other-token": other})
    other_headers = {"Authorization": "Bearer other-token"}
    _connect(settings, profile_id)
    monkeypatch.setattr(gmail_service, "build_gmail_client", lambda settings, token: FakeGmailClient([_message("m1")]))

    assert client.get("/api/v1/auth/gmail/status", headers=other_headers, params={"profile_id": profile_id}).status_code == 404
    assert client.post("/api/v1/import/gmail", headers=other_headers, json={"profile_id": profile_id}).status_code == 404
    assert client.post("/api/v1/auth/gmail/disconnect", headers=other_headers, params={"profile_id": profile_id}).status_code == 404
