"""Read-only Gmail OAuth orchestration, approved filtering, and durable sync.

Design constraints enforced here:

* OAuth tokens are stored only as Fernet ciphertext in SQLite.
* Raw email bodies live only in memory. ``emails.body_text`` is always NULL.
* Filtering (sender allowlist, labels, date range, OTP/security) happens before
  email processing and before any write.
* A Gmail ``historyId`` cursor is advanced only after a fully successful fetch.
* Failed messages are replayed by re-fetching the immutable Gmail message, never
  by persisting the original body.
"""
from __future__ import annotations

import secrets
import sqlite3
from datetime import datetime, timedelta

from pipeline.shared.contracts import RawEmail

from .config import Settings
from .database import connect, transaction
from .gmail_client import (
    GmailError,
    GmailMessage,
    HttpGmailClient,
    build_authorization_url,
    create_pkce_pair,
    exchange_code,
    granted_readonly,
    refresh_access_token,
    revoke_token,
)
from .gmail_crypto import TokenStorageError, decrypt_token, encrypt_token
from .gmail_filters import (
    FILTERED_SECURITY,
    GmailFilterConfig,
    build_search_query,
    evaluate,
    sender_domain,
)
from .email_processing_adapter import EmailProcessingResult, process_raw_email
from .financial_analytics_service import AnalyticsIntegrationError
from .sync_service import (
    aggregate_run_status,
    apply_email_result,
    canonical_email_hash,
    iso_utc,
    parse_utc,
    recover_stale_claims,
    run_analytics_finalization,
    serialize_run,
    utc_now,
)

OAUTH_STATE_TTL_SECONDS = 600
ACCESS_TOKEN_SKEW_SECONDS = 60
SYNC_PAGE_SIZE = 100

MISSING_CLIENT_ID = "GOOGLE_CLIENT_ID"
MISSING_CLIENT_SECRET = "GOOGLE_CLIENT_SECRET"
MISSING_REDIRECT_URI = "GOOGLE_REDIRECT_URI"
MISSING_ENCRYPTION_KEY = "KUBIQ_TOKEN_ENCRYPTION_KEY"
MISSING_FILTER = "KUBIQ_GMAIL_SENDER_ALLOWLIST or KUBIQ_GMAIL_LABELS"


class GmailServiceError(RuntimeError):
    def __init__(self, code: str, message: str, status_code: int = 409):
        super().__init__(code)
        self.code = code
        self.message = message
        self.status_code = status_code


def _service_error(exc: GmailError) -> GmailServiceError:
    if exc.code in {"OAUTH_INVALID_GRANT", "GMAIL_AUTH_FAILED"}:
        return GmailServiceError("GMAIL_RECONNECT_REQUIRED", "Gmail authorization expired or was revoked. Reconnect Gmail.", 401)
    if exc.code in {"OAUTH_UNAVAILABLE", "GMAIL_UNAVAILABLE", "GMAIL_RATE_LIMIT"}:
        return GmailServiceError(exc.code, "Gmail is temporarily unavailable. Try again later.", 503)
    if exc.code == "OAUTH_SCOPE_MISSING":
        return GmailServiceError("GMAIL_SCOPE_MISSING", "The required read-only Gmail scope was not granted.", 403)
    if exc.code == "GMAIL_NOT_FOUND":
        return GmailServiceError("GMAIL_NOT_FOUND", "The requested Gmail message or history is unavailable.", 404)
    if exc.code == "OAUTH_INVALID_RESPONSE" or exc.code == "GMAIL_INVALID_RESPONSE":
        return GmailServiceError(exc.code, "Google returned an unreadable response.", 502)
    return GmailServiceError(exc.code, "Gmail rejected the read-only request.", 502)


def gate_status(settings: Settings) -> dict:
    if not settings.gmail_enabled:
        return {"enabled": False, "configured": False, "missing": [], "reason": "DISABLED"}
    missing: list[str] = []
    if not settings.google_client_id:
        missing.append(MISSING_CLIENT_ID)
    if not settings.google_client_secret:
        missing.append(MISSING_CLIENT_SECRET)
    if not settings.google_redirect_uri:
        missing.append(MISSING_REDIRECT_URI)
    if not settings.token_encryption_key:
        missing.append(MISSING_ENCRYPTION_KEY)
    if not settings.gmail_sender_allowlist and not settings.gmail_labels:
        missing.append(MISSING_FILTER)
    return {
        "enabled": True,
        "configured": not missing,
        "missing": missing,
        "reason": None if not missing else "CONFIG_MISSING",
    }


def _require_ready(settings: Settings) -> dict:
    gate = gate_status(settings)
    if not gate["enabled"]:
        raise GmailServiceError("DISABLED", "Email-provider import is disabled in this build.", 501)
    if not gate["configured"]:
        raise GmailServiceError("GMAIL_NOT_CONFIGURED", "Gmail integration is not fully configured.", 503)
    return gate


def build_gmail_client(settings: Settings, access_token: str) -> HttpGmailClient:
    """Seam used by tests to inject a fake read-only client."""
    return HttpGmailClient(access_token)


def _filter_config(settings: Settings, allowed_label_ids: frozenset[str] = frozenset()) -> GmailFilterConfig:
    return GmailFilterConfig(
        sender_allowlist=settings.gmail_sender_allowlist,
        label_names=settings.gmail_labels,
        from_date=settings.gmail_from_date,
        allowed_label_ids=allowed_label_ids,
    )


def _connection(conn: sqlite3.Connection, profile_id: int):
    return conn.execute("SELECT * FROM gmail_connections WHERE profile_id=?", (profile_id,)).fetchone()


def connection_status(database_path, settings: Settings, profile_id: int) -> dict:
    gate = gate_status(settings)
    conn = connect(database_path)
    try:
        row = _connection(conn, profile_id)
    finally:
        conn.close()
    connected = bool(row and row["status"] == "CONNECTED" and row["encrypted_refresh_token"])
    return {
        "profile_id": profile_id,
        "enabled": gate["enabled"],
        "configured": gate["configured"],
        "missing": gate["missing"],
        "connected": connected,
        "status": row["status"] if row else "DISCONNECTED",
        "account_email": row["account_email"] if row else None,
        "scopes": [part for part in (row["scopes"] or "").split() if part] if row else [],
        "last_sync_at": row["last_sync_at"] if row else None,
        "last_sync_status": row["last_sync_status"] if row else None,
        "last_sync_error_code": row["last_sync_error_code"] if row else None,
        "has_history_cursor": bool(row and row["history_id"]),
    }


def start_oauth(database_path, settings: Settings, profile_id: int) -> dict:
    _require_ready(settings)
    verifier, challenge = create_pkce_pair()
    state = secrets.token_urlsafe(32)
    now = utc_now()
    expires_at = iso_utc(now + timedelta(seconds=OAUTH_STATE_TTL_SECONDS))
    url = build_authorization_url(
        client_id=settings.google_client_id or "",
        redirect_uri=settings.google_redirect_uri or "",
        state=state,
        scopes=settings.gmail_scopes,
        code_challenge=challenge,
    )
    with transaction(database_path) as conn:
        conn.execute(
            "DELETE FROM gmail_oauth_states WHERE profile_id=? AND (used_at IS NOT NULL OR expires_at<=?)",
            (profile_id, iso_utc(now)),
        )
        conn.execute(
            "INSERT INTO gmail_oauth_states(state,profile_id,code_verifier,expires_at) VALUES (?,?,?,?)",
            (state, profile_id, verifier, expires_at),
        )
    return {"authorization_url": url, "state": state, "expires_at": expires_at}


def handle_callback(database_path, settings: Settings, *, state: str | None, code: str | None, error: str | None) -> dict:
    _require_ready(settings)
    now = utc_now()
    with transaction(database_path) as conn:
        row = conn.execute("SELECT * FROM gmail_oauth_states WHERE state=?", (state,)).fetchone() if state else None
        expires = parse_utc(row["expires_at"]) if row else None
        if row is None or row["used_at"] is not None or expires is None or expires <= now:
            raise GmailServiceError("INVALID_STATE", "The OAuth state is invalid or expired.", 400)
        consumed = conn.execute(
            "UPDATE gmail_oauth_states SET used_at=? WHERE state=? AND used_at IS NULL",
            (iso_utc(now), state),
        )
        if consumed.rowcount != 1:
            raise GmailServiceError("INVALID_STATE", "The OAuth state is invalid or expired.", 400)
        profile_id = row["profile_id"]
        verifier = row["code_verifier"]

    if error:
        raise GmailServiceError("CONSENT_DENIED", "Google authorization was not granted.", 400)
    if not code:
        raise GmailServiceError("INVALID_REQUEST", "The OAuth callback did not include a code.", 400)

    try:
        token = exchange_code(
            client_id=settings.google_client_id or "",
            client_secret=settings.google_client_secret or "",
            redirect_uri=settings.google_redirect_uri or "",
            code=code,
            code_verifier=verifier,
        )
    except GmailError as exc:
        raise _service_error(exc) from None
    if not granted_readonly(token.scopes):
        raise GmailServiceError("GMAIL_SCOPE_MISSING", "The required read-only Gmail scope was not granted.", 403)
    if not token.refresh_token:
        raise GmailServiceError("OAUTH_NO_REFRESH_TOKEN", "Google did not return an offline refresh token; reconnect with consent.", 400)

    account_email = None
    try:
        profile = build_gmail_client(settings, token.access_token).get_profile()
        account_email = str(profile.get("emailAddress") or "").strip() or None
    except GmailError:
        account_email = None

    expires_at = iso_utc(now + timedelta(seconds=max(0, token.expires_in)))
    try:
        encrypted_refresh = encrypt_token(token.refresh_token, settings.token_encryption_key)
        encrypted_access = encrypt_token(token.access_token, settings.token_encryption_key)
    except TokenStorageError:
        raise GmailServiceError("GMAIL_TOKEN_STORAGE", "Gmail authorization could not be stored securely.", 503) from None

    with transaction(database_path) as conn:
        conn.execute(
            """INSERT INTO gmail_connections(
                   profile_id, account_email, encrypted_refresh_token, encrypted_access_token,
                   access_token_expires_at, scopes, history_id, status, connected_at, updated_at
               )
               VALUES (?,?,?,?,?,?,NULL,'CONNECTED',?,?)
               ON CONFLICT(profile_id) DO UPDATE SET
                   account_email=excluded.account_email,
                   encrypted_refresh_token=excluded.encrypted_refresh_token,
                   encrypted_access_token=excluded.encrypted_access_token,
                   access_token_expires_at=excluded.access_token_expires_at,
                   scopes=excluded.scopes,
                   history_id=NULL,
                   status='CONNECTED',
                   last_sync_status=NULL,
                   last_sync_error_code=NULL,
                   updated_at=excluded.updated_at""",
            (
                profile_id,
                account_email,
                encrypted_refresh,
                encrypted_access,
                expires_at,
                " ".join(token.scopes),
                iso_utc(now),
                iso_utc(now),
            ),
        )
    return {"profile_id": profile_id, "connected": True, "account_email": account_email}


def disconnect(database_path, settings: Settings, profile_id: int) -> dict:
    conn = connect(database_path)
    try:
        row = _connection(conn, profile_id)
    finally:
        conn.close()
    if row is None:
        return {"profile_id": profile_id, "connected": False, "revoked": False, "tokens_deleted": True}

    token = None
    if row["encrypted_refresh_token"]:
        try:
            token = decrypt_token(row["encrypted_refresh_token"], settings.token_encryption_key)
        except TokenStorageError:
            token = None
    revoked = False
    if token:
        try:
            revoked = revoke_token(token)
        except GmailError:
            revoked = False

    now_iso = iso_utc(utc_now())
    with transaction(database_path) as conn:
        conn.execute(
            """UPDATE gmail_connections
               SET encrypted_refresh_token=NULL, encrypted_access_token=NULL,
                   access_token_expires_at=NULL, history_id=NULL, status='REVOKED',
                   last_sync_status='DISCONNECTED', last_sync_error_code=NULL, updated_at=?
               WHERE profile_id=?""",
            (now_iso, profile_id),
        )
        conn.execute("DELETE FROM gmail_oauth_states WHERE profile_id=?", (profile_id,))
    return {"profile_id": profile_id, "connected": False, "revoked": revoked, "tokens_deleted": True}


def _mark_connection(database_path, profile_id: int, *, sync_status: str, error_code: str | None, now: datetime) -> None:
    with transaction(database_path) as conn:
        conn.execute(
            """UPDATE gmail_connections
               SET last_sync_at=?, last_sync_status=?, last_sync_error_code=?, updated_at=?
               WHERE profile_id=?""",
            (iso_utc(now), sync_status, error_code, iso_utc(now), profile_id),
        )


def _access_token(database_path, settings: Settings, profile_id: int, row) -> str:
    now = utc_now()
    cached = None
    if row["encrypted_access_token"]:
        try:
            cached = decrypt_token(row["encrypted_access_token"], settings.token_encryption_key)
        except TokenStorageError:
            cached = None
    expires = parse_utc(row["access_token_expires_at"])
    if cached and expires and expires - timedelta(seconds=ACCESS_TOKEN_SKEW_SECONDS) > now:
        return cached

    try:
        refresh = decrypt_token(row["encrypted_refresh_token"], settings.token_encryption_key)
    except TokenStorageError:
        raise GmailServiceError("GMAIL_RECONNECT_REQUIRED", "Stored Gmail authorization cannot be used; reconnect Gmail.", 401) from None
    try:
        token = refresh_access_token(
            client_id=settings.google_client_id or "",
            client_secret=settings.google_client_secret or "",
            refresh_token=refresh,
        )
    except GmailError as exc:
        if exc.code == "OAUTH_INVALID_GRANT":
            with transaction(database_path) as conn:
                conn.execute(
                    """UPDATE gmail_connections
                       SET encrypted_refresh_token=NULL, encrypted_access_token=NULL,
                           access_token_expires_at=NULL, status='REVOKED',
                           last_sync_status='FAILED', last_sync_error_code='OAUTH_INVALID_GRANT', updated_at=?
                       WHERE profile_id=?""",
                    (iso_utc(now), profile_id),
                )
        raise _service_error(exc) from None
    if token.scopes and not granted_readonly(token.scopes):
        raise GmailServiceError("GMAIL_SCOPE_MISSING", "The required read-only Gmail scope was not granted.", 403)

    new_refresh = token.refresh_token or refresh
    try:
        encrypted_access = encrypt_token(token.access_token, settings.token_encryption_key)
        encrypted_refresh = encrypt_token(new_refresh, settings.token_encryption_key)
    except TokenStorageError:
        raise GmailServiceError("GMAIL_TOKEN_STORAGE", "Gmail authorization could not be stored securely.", 503) from None
    expires_at = iso_utc(now + timedelta(seconds=max(0, token.expires_in)))
    with transaction(database_path) as conn:
        conn.execute(
            """UPDATE gmail_connections
               SET encrypted_access_token=?, encrypted_refresh_token=?,
                   access_token_expires_at=?, updated_at=?
               WHERE profile_id=? AND status='CONNECTED'""",
            (encrypted_access, encrypted_refresh, expires_at, iso_utc(now), profile_id),
        )
    return token.access_token


def _resolve_label_ids(client, config: GmailFilterConfig) -> frozenset[str]:
    if not config.label_names:
        return frozenset()
    try:
        payload = client.list_labels()
    except GmailError as exc:
        raise _service_error(exc) from None
    mapping = {
        str(item.get("name", "")).casefold(): str(item.get("id", ""))
        for item in payload.get("labels") or []
        if isinstance(item, dict) and item.get("id")
    }
    missing = [name for name in config.label_names if name.casefold() not in mapping]
    if missing:
        raise GmailServiceError("GMAIL_LABEL_NOT_FOUND", "A configured Gmail label was not found.", 503)
    return frozenset(mapping[name.casefold()] for name in config.label_names)


def _load_filter_config(settings: Settings, client) -> GmailFilterConfig:
    base = _filter_config(settings)
    if not base.has_config:
        raise GmailServiceError("GMAIL_NOT_CONFIGURED", "Gmail filtering rules are not configured.", 503)
    return _filter_config(settings, _resolve_label_ids(client, base))


def _raw_from_message(message: GmailMessage) -> RawEmail:
    return RawEmail(
        message_id=message.message_id,
        sender_domain=sender_domain(message.sender) or "unknown.invalid",
        received_at=message.received_at,
        subject=message.subject,
        body_text=message.body_text,
    )


def _collect_initial(client, config: GmailFilterConfig, max_messages: int):
    query = build_search_query(config)
    messages: list[GmailMessage] = []
    seen: set[str] = set()
    page_token = None
    next_history = None
    truncated = False
    fetch_error: GmailError | None = None
    while True:
        try:
            page = client.list_messages(
                query,
                page_token=page_token,
                max_results=min(SYNC_PAGE_SIZE, max(1, max_messages - len(messages))),
            )
        except GmailError as exc:
            fetch_error = exc
            break
        next_history = page.get("historyId") or next_history
        for item in page.get("messages") or []:
            message_id = item.get("id") if isinstance(item, dict) else None
            if not message_id or message_id in seen:
                continue
            if len(messages) >= max_messages:
                truncated = True
                break
            try:
                message = client.get_message(message_id)
            except GmailError as exc:
                fetch_error = exc
                break
            seen.add(message_id)
            messages.append(message)
        if fetch_error or truncated:
            break
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    return messages, next_history, truncated, fetch_error


def _collect_incremental(client, start_history_id: str, max_messages: int):
    message_ids: list[str] = []
    seen: set[str] = set()
    page_token = None
    next_history = None
    fetch_error: GmailError | None = None
    expired = False
    while True:
        try:
            page = client.history_list(start_history_id, page_token=page_token, max_results=SYNC_PAGE_SIZE)
        except GmailError as exc:
            if exc.code == "GMAIL_NOT_FOUND":
                expired = True
            else:
                fetch_error = exc
            break
        next_history = page.get("historyId") or next_history
        for entry in page.get("history") or []:
            for added in (entry or {}).get("messagesAdded") or []:
                message_id = ((added or {}).get("message") or {}).get("id")
                if message_id and message_id not in seen:
                    seen.add(message_id)
                    message_ids.append(message_id)
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    if expired:
        return None, None, False, None

    messages: list[GmailMessage] = []
    truncated = False
    for message_id in message_ids:
        if len(messages) >= max_messages:
            truncated = True
            break
        try:
            messages.append(client.get_message(message_id))
        except GmailError as exc:
            fetch_error = exc
            break
    return messages, next_history, truncated, fetch_error


def _terminal_state(row, now: datetime) -> bool:
    status = row["processing_status"]
    if status == "PROCESSING":
        expires = parse_utc(row["claim_expires_at"])
        return expires is not None and expires > now
    if status == "FAILED" and not row["retryable"]:
        return True
    return status not in {"FAILED", "PENDING", "PROCESSING"}


def _persist_batch(
    database_path,
    profile_id: int,
    prepared: list[tuple[RawEmail, str]],
    *,
    skipped_filter: int,
    skipped_otp: int,
    fetch_error_code: str | None,
    truncated: bool,
    now: datetime,
) -> dict:
    conn = connect(database_path)
    planned: list[tuple[RawEmail, str, bool]] = []
    try:
        for raw, digest in prepared:
            existing = conn.execute(
                """SELECT id,content_hash,processing_status,attempt_count,retryable,claim_expires_at
                   FROM emails WHERE profile_id=? AND source_message_id=?""",
                (profile_id, raw.message_id),
            ).fetchone()
            conflict = existing is not None and existing["content_hash"] != digest
            terminal = existing is not None and not conflict and _terminal_state(existing, now)
            planned.append((raw, digest, not conflict and not terminal))
    finally:
        conn.close()

    processing: dict[str, EmailProcessingResult] = {}
    for raw, _, should_process in planned:
        if not should_process:
            continue
        try:
            processing[raw.message_id] = process_raw_email(raw)
        except Exception:
            processing[raw.message_id] = EmailProcessingResult(
                "FAILED", "FAILED", None, None, error_code="PROCESSING_FAILURE"
            )

    transactions_created = 0
    duplicates_skipped = 0
    rejected = 0
    retryable_count = 0
    needs_replay_count = 0
    with transaction(database_path) as conn:
        recover_stale_claims(conn, profile_id, now=now)
        run_id = conn.execute(
            """INSERT INTO ingestion_runs(
                   profile_id, source_type, status, analytics_status,
                   emails_seen, emails_skipped_filter, emails_skipped_otp
               )
               VALUES (?, 'gmail', 'RUNNING', 'PENDING', ?, ?, ?)""",
            (profile_id, len(prepared) + skipped_filter + skipped_otp, skipped_filter, skipped_otp),
        ).lastrowid

        for raw, digest, _ in planned:
            existing = conn.execute(
                """SELECT id,content_hash,processing_status,attempt_count,retryable,claim_expires_at
                   FROM emails WHERE profile_id=? AND source_message_id=?""",
                (profile_id, raw.message_id),
            ).fetchone()
            if existing is not None and existing["content_hash"] != digest:
                rejected += 1
                continue
            if existing is not None and _terminal_state(existing, now):
                duplicates_skipped += 1
                continue
            result = processing.get(raw.message_id) or EmailProcessingResult(
                "FAILED", "FAILED", None, None, error_code="PROCESSING_FAILURE"
            )
            _, transaction_id, is_retryable, needs_replay = apply_email_result(
                conn,
                profile_id=profile_id,
                run_id=run_id,
                raw=raw,
                digest=digest,
                result=result,
                existing=existing,
                now=now,
            )
            if transaction_id is not None:
                transactions_created += 1
            if is_retryable:
                retryable_count += 1
            if needs_replay:
                needs_replay_count += 1

        analytics_status, analytics_error = run_analytics_finalization(conn, profile_id, run_id)
        counts = conn.execute(
            """SELECT SUM(processing_status='FAILED') AS failed,
                      SUM(processing_status='NEEDS_REVIEW') AS needs_review
               FROM emails WHERE profile_id=? AND run_id=?""",
            (profile_id, run_id),
        ).fetchone()
        failed = counts["failed"] or 0
        needs_review = counts["needs_review"] or 0
        status = aggregate_run_status(
            transactions_created=transactions_created,
            duplicates_skipped=duplicates_skipped,
            needs_review=needs_review,
            failed=failed,
            retryable=retryable_count,
            analytics_status=analytics_status,
        )
        last_error = analytics_error
        if fetch_error_code:
            last_error = fetch_error_code
            status = "PARTIAL" if (transactions_created or duplicates_skipped) else "RETRYABLE"
        if truncated:
            last_error = last_error or "GMAIL_SYNC_TRUNCATED"
            status = "PARTIAL" if status == "COMPLETED" else status
        if rejected:
            last_error = last_error or "IDEMPOTENCY_CONFLICT"
            status = "PARTIAL" if status != "FAILED" else "FAILED"

        conn.execute(
            """UPDATE ingestion_runs
               SET finished_at=?, transactions_created=?, emails_skipped_duplicate=?,
                   emails_retryable=?, emails_failed=?, emails_needs_replay=?,
                   emails_rejected=?, status=?, last_error_code=?
               WHERE id=? AND profile_id=?""",
            (
                iso_utc(now), transactions_created, duplicates_skipped,
                retryable_count, failed, needs_replay_count,
                rejected, status, last_error,
                run_id, profile_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM ingestion_runs WHERE id=? AND profile_id=?",
            (run_id, profile_id),
        ).fetchone()
        summary = serialize_run(conn, profile_id, row)
        summary["run_id"] = summary["id"]
        summary["truncated"] = truncated
        return summary


def sync_gmail(database_path, settings: Settings, profile_id: int, *, client=None, now: datetime | None = None) -> dict:
    _require_ready(settings)
    now = now or utc_now()
    conn = connect(database_path)
    try:
        row = _connection(conn, profile_id)
    finally:
        conn.close()
    if row is None or row["status"] != "CONNECTED" or not row["encrypted_refresh_token"]:
        raise GmailServiceError("GMAIL_NOT_CONNECTED", "Connect Gmail for this profile before syncing.", 409)

    if client is None:
        client = build_gmail_client(settings, _access_token(database_path, settings, profile_id, row))

    filter_cfg = _load_filter_config(settings, client)
    mode = "incremental" if row["history_id"] else "initial"
    fetch_error: GmailError | None = None

    if mode == "incremental":
        messages, next_history, truncated, fetch_error = _collect_incremental(
            client, row["history_id"], settings.gmail_max_messages
        )
        if messages is None:
            with transaction(database_path) as conn:
                conn.execute(
                    "UPDATE gmail_connections SET history_id=NULL, updated_at=? WHERE profile_id=?",
                    (iso_utc(now), profile_id),
                )
            mode = "resync"
            messages, next_history, truncated, fetch_error = _collect_initial(
                client, filter_cfg, settings.gmail_max_messages
            )
    else:
        messages, next_history, truncated, fetch_error = _collect_initial(
            client, filter_cfg, settings.gmail_max_messages
        )

    if mode in {"initial", "resync"} and not next_history and fetch_error is None:
        try:
            next_history = client.get_profile().get("historyId")
        except GmailError as exc:
            fetch_error = exc

    if fetch_error is not None and not messages:
        _mark_connection(
            database_path, profile_id,
            sync_status="FAILED", error_code=fetch_error.code, now=now,
        )
        raise _service_error(fetch_error) from None

    prepared: list[tuple[RawEmail, str]] = []
    skipped_filter = 0
    skipped_otp = 0
    for message in messages:
        decision = evaluate(message, filter_cfg)
        if decision.allowed:
            raw = _raw_from_message(message)
            prepared.append((raw, canonical_email_hash(raw)))
        elif decision.reason == FILTERED_SECURITY:
            skipped_otp += 1
        else:
            skipped_filter += 1

    try:
        summary = _persist_batch(
            database_path,
            profile_id,
            prepared,
            skipped_filter=skipped_filter,
            skipped_otp=skipped_otp,
            fetch_error_code=fetch_error.code if fetch_error else None,
            truncated=truncated,
            now=now,
        )
    except AnalyticsIntegrationError:
        raise GmailServiceError("ANALYTICS_UNAVAILABLE", "financial analytics analytics could not be completed.", 503) from None

    advance = fetch_error is None and not truncated and bool(next_history)
    with transaction(database_path) as conn:
        if advance:
            conn.execute(
                """UPDATE gmail_connections
                   SET history_id=?, last_sync_at=?, last_sync_status=?,
                       last_sync_error_code=?, updated_at=?
                   WHERE profile_id=?""",
                (
                    str(next_history), iso_utc(now), summary["status"],
                    summary["last_error_code"], iso_utc(now), profile_id,
                ),
            )
        else:
            conn.execute(
                """UPDATE gmail_connections
                   SET last_sync_at=?, last_sync_status=?, last_sync_error_code=?, updated_at=?
                   WHERE profile_id=?""",
                (iso_utc(now), summary["status"], summary["last_error_code"], iso_utc(now), profile_id),
            )
    summary["mode"] = mode
    return summary


def load_replay_emails(
    database_path,
    settings: Settings,
    profile_id: int,
    run_id: int,
    *,
    client=None,
    now: datetime | None = None,
) -> list[RawEmail]:
    """Re-fetch retryable Gmail messages for a run and re-apply current filters."""
    _require_ready(settings)
    now = now or utc_now()
    conn = connect(database_path)
    try:
        row = _connection(conn, profile_id)
        retry_rows = conn.execute(
            """SELECT id,source_message_id,content_hash FROM emails
               WHERE profile_id=? AND run_id=? AND processing_status='FAILED' AND retryable=1
               ORDER BY id""",
            (profile_id, run_id),
        ).fetchall()
    finally:
        conn.close()
    if row is None or row["status"] != "CONNECTED" or not row["encrypted_refresh_token"]:
        raise GmailServiceError("GMAIL_NOT_CONNECTED", "Connect Gmail for this profile before retrying.", 409)
    if not retry_rows:
        return []

    if client is None:
        client = build_gmail_client(settings, _access_token(database_path, settings, profile_id, row))
    filter_cfg = _load_filter_config(settings, client)

    raws: list[RawEmail] = []
    now_filtered: list[tuple[int, str]] = []
    for email_row in retry_rows:
        try:
            message = client.get_message(email_row["source_message_id"])
        except GmailError as exc:
            if exc.code == "GMAIL_NOT_FOUND":
                now_filtered.append((email_row["id"], "SOURCE_MESSAGE_GONE"))
                continue
            raise _service_error(exc) from None
        decision = evaluate(message, filter_cfg)
        if not decision.allowed:
            now_filtered.append((email_row["id"], decision.reason or "FILTERED"))
            continue
        raw = _raw_from_message(message)
        if canonical_email_hash(raw) != email_row["content_hash"]:
            raise GmailServiceError(
                "IDEMPOTENCY_CONFLICT",
                "Replay content does not match the original source_message_id hash.",
                409,
            )
        raws.append(raw)

    if now_filtered:
        with transaction(database_path) as conn:
            for email_id, reason in now_filtered:
                conn.execute(
                    """UPDATE emails
                       SET processing_status='SKIPPED', retryable=0, needs_source_replay=0,
                           last_error_code=?, processed_at=?, claim_expires_at=NULL, claimed_by=NULL
                       WHERE id=? AND profile_id=?""",
                    (reason, iso_utc(now), email_id, profile_id),
                )
    return raws
