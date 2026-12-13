"""KubIQ Phase 1 FastAPI app. Provider/email-body ingestion is disabled."""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from datetime import date

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from pipeline.shared.contracts import RawEmail

from .auth import Principal, authenticate, authorize_profile, static_principal
from .chat_service import answer_chat_query, compute_summary
from .config import Settings, load_settings, validate_security_settings
from .database import connect, migrate, transaction
from .error_boundary import ErrorBoundaryMiddleware
from .logging_utils import install_log_redaction
from .rate_limit import RateLimitMiddleware
from .security_headers import SecurityHeadersMiddleware
from .sessions import create_session, revoke_profile_sessions, revoke_session
from .gmail_service import (
    GmailServiceError,
    connection_status as gmail_connection_status,
    disconnect as gmail_disconnect,
    gate_status as gmail_gate_status,
    handle_callback as gmail_handle_callback,
    load_replay_emails as gmail_load_replay_emails,
    start_oauth as gmail_start_oauth,
    sync_gmail,
)
from .financial_analytics_service import AnalyticsIntegrationError, recompute_profile_analytics
from .email_processing_adapter import EmailProcessingResult, process_raw_email
from pipeline.financial_analytics.src.independent.engine import run_independent_insights
from .schemas import (
    ChatQueryRequest,
    IngestionRunRetryRequest,
    LoginRequest,
    ProfileCreate,
    SampleImport,
    TransactionCorrection,
)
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


def _gmail_http(exc: GmailServiceError) -> HTTPException:
    return HTTPException(exc.status_code, {"code": exc.code, "message": exc.message})


def _oauth_page(connected: bool, message: str) -> str:
    status = "connected" if connected else "error"
    return (
        "<!doctype html><html><head><meta charset=\"utf-8\"><title>KubIQ Gmail</title></head>"
        f"<body style=\"font-family:sans-serif;padding:2rem\"><h1>KubIQ Gmail</h1><p>{message}</p>"
        f"<script>if(window.opener){{window.opener.postMessage({{type:'kubiq-gmail',status:'{status}'}},'*');}}</script>"
        "</body></html>"
    )


def _refresh_analytics(conn, profile_id: int, start: str | None = None,
                end: str | None = None, horizon: int = 3) -> dict:
    try:
        return recompute_profile_analytics(
            conn, profile_id, start=start, end=end, horizon=horizon
        )
    except AnalyticsIntegrationError as exc:
        message = str(exc)
        if "currency" in message.lower():
            code, status, public = "UNSUPPORTED_CURRENCY", 422, "Financial analytics currently support INR transactions only."
        elif "date" in message.lower() or "range" in message.lower() or "horizon" in message.lower():
            code, status, public = "INVALID_ANALYTICS_INPUT", 400, "Analytics date bounds or forecast horizon are invalid."
        else:
            code, status, public = "INVALID_ANALYTICS_RESULT", 422, "Analytics returned data that cannot be safely persisted."
        raise HTTPException(status, {"code": code, "message": public}) from None
    except Exception:
        # Never expose transaction, merchant, model, or library details.
        raise HTTPException(503, {"code": "ANALYTICS_UNAVAILABLE", "message": "Analytics could not be completed."}) from None


def _transaction_json(row: sqlite3.Row) -> dict:
    result = dict(row)
    for field in ("is_primary", "counts_in_totals", "user_corrected"):
        if field in result:
            result[field] = bool(result[field])
    return result


def _sample_email_batch(database_path, profile_id: int, emails, *, now=None) -> dict:
    """Infer in memory, then atomically persist metadata, durable sync state, and extracted values."""
    now = now or utc_now()
    now_iso = iso_utc(now)
    conn = connect(database_path)
    try:
        profile = conn.execute("SELECT source_type FROM profiles WHERE id=?", (profile_id,)).fetchone()
        if profile is None:
            raise HTTPException(404, {"code": "NOT_FOUND", "message": "Profile not found."})
        if profile["source_type"] not in {"sample", "synthetic"}:
            raise HTTPException(422, {"code": "INVALID_SOURCE", "message": "Only synthetic/sample profiles are accepted."})
    finally:
        conn.close()

    prepared: list[tuple[RawEmail, str]] = []
    unique: dict[str, tuple[RawEmail, str]] = {}
    request_duplicates: set[str] = set()
    for item in emails:
        raw = RawEmail(**item.model_dump())
        digest = canonical_email_hash(raw)
        prior_in_request = unique.get(raw.message_id)
        if prior_in_request:
            if prior_in_request[1] != digest:
                raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT", "message": "This message_id has different content in the same request."})
            request_duplicates.add(raw.message_id)
        else:
            unique[raw.message_id] = (raw, digest)
            prepared.append((raw, digest))

    # Fast preflight avoids inference for completed/non-retryable/active-claim messages.
    terminal_rows: dict[str, tuple[str, int | None]] = {}
    conn = connect(database_path)
    try:
        for raw, digest in prepared:
            existing = conn.execute(
                """SELECT id,content_hash,processing_status,retryable,claim_expires_at
                   FROM emails WHERE profile_id=? AND source_message_id=?""",
                (profile_id, raw.message_id),
            ).fetchone()
            if not existing:
                continue
            if existing["content_hash"] != digest:
                raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT", "message": "This source_message_id was already imported with different content."})
            status = existing["processing_status"]
            if status == "PROCESSING":
                exp = parse_utc(existing["claim_expires_at"])
                if exp is not None and exp > now:
                    terminal_rows[raw.message_id] = ("PROCESSING", None)
                continue
            if status == "FAILED" and not existing["retryable"]:
                terminal_rows[raw.message_id] = ("FAILED", None)
                continue
            if status not in {"FAILED", "PENDING", "PROCESSING"}:
                txn = conn.execute("SELECT id FROM transactions WHERE email_id=? ORDER BY id LIMIT 1", (existing["id"],)).fetchone()
                terminal_rows[raw.message_id] = (status, txn["id"] if txn else None)
    finally:
        conn.close()

    processing: dict[str, EmailProcessingResult] = {}
    for raw, _ in prepared:
        if raw.message_id in terminal_rows:
            continue
        try:
            processing[raw.message_id] = process_raw_email(raw)
        except Exception:
            processing[raw.message_id] = EmailProcessingResult(
                "FAILED", "FAILED", None, None, error_code="PROCESSING_FAILURE"
            )

    by_id: dict[str, dict] = {}
    transactions_created = 0
    retryable_count = 0
    needs_replay_count = 0
    with transaction(database_path) as conn:
        profile = conn.execute("SELECT source_type FROM profiles WHERE id=?", (profile_id,)).fetchone()
        if profile is None or profile["source_type"] not in {"sample", "synthetic"}:
            raise HTTPException(422, {"code": "INVALID_SOURCE", "message": "Only synthetic/sample profiles are accepted."})
        recover_stale_claims(conn, profile_id, now=now)
        run_id = conn.execute(
            "INSERT INTO ingestion_runs(profile_id,source_type,status,analytics_status) VALUES (?,?,'RUNNING','PENDING')",
            (profile_id, profile["source_type"]),
        ).lastrowid

        for raw, digest in prepared:
            existing = conn.execute(
                """SELECT id,content_hash,processing_status,attempt_count,retryable,claim_expires_at
                   FROM emails WHERE profile_id=? AND source_message_id=?""",
                (profile_id, raw.message_id),
            ).fetchone()
            if existing and existing["content_hash"] != digest:
                raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT", "message": "This source_message_id was already imported with different content."})
            if existing:
                st = existing["processing_status"]
                active_claim = st == "PROCESSING" and (parse_utc(existing["claim_expires_at"]) or now) > now
                exhausted_fail = st == "FAILED" and not existing["retryable"]
                if active_claim or exhausted_fail or st not in {"FAILED", "PENDING", "PROCESSING"}:
                    txn = conn.execute("SELECT id FROM transactions WHERE email_id=? ORDER BY id LIMIT 1", (existing["id"],)).fetchone()
                    by_id[raw.message_id] = {
                        "message_id": raw.message_id,
                        "outcome": "SKIPPED_DUPLICATE",
                        "processing_status": st,
                        "error_code": None,
                        "transaction_id": txn["id"] if txn else None,
                    }
                    continue

            result = processing[raw.message_id]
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

            by_id[raw.message_id] = {
                "message_id": raw.message_id,
                "outcome": result.outcome,
                "processing_status": result.processing_status,
                "error_code": result.error_code,
                "transaction_id": transaction_id,
            }

        analytics_status, analytics_error = run_analytics_finalization(conn, profile_id, run_id)

        results = []
        seen: set[str] = set()
        for item in emails:
            message_id = item.message_id
            if message_id in seen:
                prior_result = by_id[message_id]
                results.append({
                    **prior_result,
                    "outcome": "SKIPPED_DUPLICATE",
                    "error_code": None,
                })
            else:
                results.append(by_id[message_id])
                seen.add(message_id)
        if analytics_status == "COMPLETED":
            for item in by_id.values():
                if item["outcome"] == "TRANSACTION" and item["transaction_id"] is not None:
                    item["processing_status"] = "COMPLETED"
                    item["error_code"] = None
            for item in results:
                if item.get("transaction_id") is not None and item.get("outcome") in {"TRANSACTION", "SKIPPED_DUPLICATE"}:
                    item["processing_status"] = "COMPLETED"
                    item["error_code"] = None
        needs_review = sum(item["processing_status"] == "NEEDS_REVIEW" for item in by_id.values())
        failed = sum(item["processing_status"] == "FAILED" for item in by_id.values())
        duplicates_skipped = len(request_duplicates) + len(terminal_rows)
        run_status = aggregate_run_status(
            transactions_created=transactions_created,
            duplicates_skipped=duplicates_skipped,
            needs_review=needs_review,
            failed=failed,
            retryable=retryable_count,
            analytics_status=analytics_status,
        )
        conn.execute(
            """UPDATE ingestion_runs
               SET finished_at=?, emails_seen=?, transactions_created=?,
                   emails_skipped_duplicate=?, emails_retryable=?, emails_failed=?,
                   emails_needs_replay=?, status=?, last_error_code=?
               WHERE id=? AND profile_id=?""",
            (
                now_iso, len(emails), transactions_created,
                duplicates_skipped, retryable_count, failed,
                needs_replay_count, run_status, analytics_error,
                run_id, profile_id,
            ),
        )
    return {
        "profile_id": profile_id,
        "run_id": run_id,
        "emails_seen": len(emails),
        "transactions_created": transactions_created,
        "duplicates_skipped": duplicates_skipped,
        "needs_review": needs_review,
        "failed": failed,
        "retryable": retryable_count,
        "needs_source_replay": needs_replay_count,
        "analytics_status": analytics_status,
        "status": run_status,
        "results": results,
    }


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or load_settings()
    validate_security_settings(cfg)
    install_log_redaction()
    logger = logging.getLogger("kubiq.api")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        migrate(cfg.database_path)
        yield

    app = FastAPI(
        title="KubIQ API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if cfg.production else "/docs",
        redoc_url=None if cfg.production else "/redoc",
        openapi_url=None if cfg.production else "/openapi.json",
    )
    app.state.settings = cfg
    # Middleware order: the last one added is the outermost wrapper.
    app.add_middleware(ErrorBoundaryMiddleware, logger=logger)
    app.add_middleware(
        RateLimitMiddleware,
        enabled=cfg.rate_limit_enabled,
        requests=cfg.rate_limit_requests,
        auth_requests=cfg.auth_rate_limit_requests,
        window_seconds=cfg.rate_limit_window_seconds,
        trusted_proxies=cfg.trusted_proxies,
    )
    app.add_middleware(CORSMiddleware, allow_origins=list(cfg.cors_origins),
                       allow_credentials=False, allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type"], max_age=600)
    app.add_middleware(SecurityHeadersMiddleware, production=cfg.production)

    @app.exception_handler(RequestValidationError)
    async def request_validation_error_handler(request, exc):
        return JSONResponse(status_code=422, content={"error": {"code": "INVALID_REQUEST", "message": "Request fields or values are invalid."}})

    @app.exception_handler(sqlite3.IntegrityError)
    async def integrity_error_handler(request, exc):
        return JSONResponse(status_code=409, content={"error": {"code": "CONFLICT", "message": "The requested record conflicts with stored data."}})

    @app.exception_handler(sqlite3.Error)
    async def database_error_handler(request, exc):
        return JSONResponse(status_code=500, content={"error": {"code": "DATABASE_ERROR", "message": "A database operation failed."}})

    @app.exception_handler(HTTPException)
    async def http_error_handler(request, exc):
        detail = exc.detail
        if isinstance(detail, dict) and "code" in detail:
            return JSONResponse(status_code=exc.status_code, content={"error": detail})
        message = "Request failed." if cfg.production else str(detail)
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": "HTTP_ERROR", "message": message}})

    def principal(authorization: str | None = Header(default=None)) -> Principal:
        return authenticate(authorization, cfg)

    def profile_scope(identity: Principal, profile_id: int) -> int:
        profile_id = authorize_profile(identity, profile_id)
        conn = connect(cfg.database_path)
        try:
            if not conn.execute("SELECT 1 FROM profiles WHERE id=?", (profile_id,)).fetchone():
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Profile not found."})
            return profile_id
        finally:
            conn.close()

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/api/v1/auth/login")
    def login(payload: LoginRequest):
        """Exchange an operator-configured token for a time-limited session token."""
        identity = static_principal(payload.token, cfg)
        if identity is None:
            raise HTTPException(401, {"code": "UNAUTHORIZED", "message": "Invalid credentials."})
        if not identity.is_admin:
            conn = connect(cfg.database_path)
            try:
                exists = conn.execute("SELECT 1 FROM profiles WHERE id=?", (identity.profile_id,)).fetchone()
            finally:
                conn.close()
            if not exists:
                raise HTTPException(401, {"code": "UNAUTHORIZED", "message": "Invalid credentials."})
        token, session = create_session(
            cfg.database_path,
            profile_id=identity.profile_id,
            is_admin=identity.is_admin,
            ttl_seconds=cfg.session_ttl_seconds,
        )
        return {
            "session_token": token,
            "token_type": "Bearer",
            "issued_at": session.created_at,
            "expires_at": session.expires_at,
            "profile_id": session.profile_id,
            "is_admin": session.is_admin,
        }

    @app.get("/api/v1/auth/session")
    def current_session(identity: Principal = Depends(principal)):
        return {
            "profile_id": identity.profile_id,
            "is_admin": identity.is_admin,
            "session": identity.session_id is not None,
            "expires_at": identity.expires_at,
        }

    @app.post("/api/v1/auth/logout")
    def logout(identity: Principal = Depends(principal)):
        revoked = False
        if identity.session_id is not None:
            revoked = revoke_session(cfg.database_path, identity.session_id)
        return {"revoked": revoked}

    @app.get("/api/v1/profiles")
    def list_profiles(identity: Principal = Depends(principal)):
        conn = connect(cfg.database_path)
        try:
            if identity.is_admin:
                rows = conn.execute("SELECT id,name,source_type,created_at FROM profiles ORDER BY id").fetchall()
            else:
                rows = conn.execute("SELECT id,name,source_type,created_at FROM profiles WHERE id=?", (identity.profile_id,)).fetchall()
            return {"items": [dict(row) for row in rows]}
        finally:
            conn.close()

    @app.post("/api/v1/profiles", status_code=201)
    def create_profile(payload: ProfileCreate, identity: Principal = Depends(principal)):
        if not identity.is_admin:
            raise HTTPException(403, {"code": "FORBIDDEN", "message": "Administrator token required."})
        with transaction(cfg.database_path) as conn:
            cur = conn.execute("INSERT INTO profiles(name,source_type) VALUES (?,?)", (payload.name.strip(), payload.source_type))
            row = conn.execute("SELECT id,name,source_type,created_at FROM profiles WHERE id=?", (cur.lastrowid,)).fetchone()
            return dict(row)

    @app.post("/api/v1/import/sample", status_code=201)
    def import_sample(payload: SampleImport, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, payload.profile_id)
        if payload.emails:
            return _sample_email_batch(cfg.database_path, profile_id, payload.emails)
        with transaction(cfg.database_path) as conn:
            profile = conn.execute("SELECT source_type FROM profiles WHERE id=?", (profile_id,)).fetchone()
            if profile is None:
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Profile not found."})
            if profile["source_type"] not in {"sample", "synthetic"}:
                raise HTTPException(422, {"code": "INVALID_SOURCE", "message": "Only synthetic/sample profiles are accepted."})
            run_id = conn.execute("INSERT INTO ingestion_runs(profile_id,source_type) VALUES (?,?)", (profile_id, profile["source_type"])).lastrowid
            created = 0
            for item in payload.transactions:
                # Source identity distinguishes same-day purchases with identical amounts.
                content = item.model_dump(mode="json", exclude={"source_message_id"})
                canonical_content = json.dumps(content, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
                fingerprint = hashlib.sha256(canonical_content.encode("utf-8")).hexdigest()
                message_id = item.source_message_id
                prior = conn.execute("SELECT id FROM emails WHERE profile_id=? AND source_message_id=?",
                                     (profile_id, message_id)).fetchone()
                if prior:
                    existing = conn.execute("SELECT content_hash FROM emails WHERE id=?", (prior["id"],)).fetchone()
                    if existing["content_hash"] != fingerprint:
                        raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT", "message": "This source_message_id was already imported with different content."})
                    continue
                email_id = conn.execute(
                    """INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at,
                       is_transaction,processing_status,processed_at,run_id)
                       VALUES (?,?,?,'sample.kubiq.local',?,1,'COMPLETED',datetime('now'),?)""",
                    (profile_id, message_id, fingerprint, item.txn_date, run_id),
                ).lastrowid
                conn.execute(
                    """INSERT INTO transactions(profile_id,email_id,direction,amount_paise,currency,txn_date,
                       merchant_raw,merchant_norm,reference_id,category,txn_type)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (profile_id,email_id,item.direction,item.amount_paise,item.currency,item.txn_date,item.merchant_raw,
                     item.merchant_norm,item.reference_id,item.category,item.txn_type),
                )
                created += 1
            conn.execute(
                """UPDATE ingestion_runs
                   SET finished_at=datetime('now'), emails_seen=?, transactions_created=?,
                       status='COMPLETED', analytics_status='COMPLETED'
                   WHERE id=?""",
                (len(payload.transactions), created, run_id),
            )
            _refresh_analytics(conn, profile_id)
            return {"profile_id": profile_id, "run_id": run_id, "emails_seen": len(payload.transactions),
                    "transactions_created": created, "status": "COMPLETED"}

    @app.get("/api/v1/transactions")
    def list_transactions(profile_id: int, start: str | None = Query(default=None, alias="from"),
                          end: str | None = Query(default=None, alias="to"), category: str | None = None,
                          identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        for value in (start, end):
            if value:
                try:
                    if date.fromisoformat(value).isoformat() != value:
                        raise ValueError
                except ValueError as exc:
                    raise HTTPException(400, {"code": "INVALID_DATE", "message": "Date filters must use YYYY-MM-DD."}) from exc
        clauses, args = ["profile_id=?"], [profile_id]
        if start:
            clauses.append("txn_date>=?"); args.append(start)
        if end:
            clauses.append("txn_date<=?"); args.append(end)
        if category:
            clauses.append("category=?"); args.append(category)
        conn = connect(cfg.database_path)
        try:
            rows = conn.execute("SELECT * FROM transactions WHERE " + " AND ".join(clauses) + " ORDER BY txn_date DESC,id DESC", args).fetchall()
            return {"profile_id": profile_id, "count": len(rows), "items": [_transaction_json(row) for row in rows]}
        finally:
            conn.close()

    @app.patch("/api/v1/transactions/{transaction_id}")
    def correct_transaction(transaction_id: int, profile_id: int, payload: TransactionCorrection,
                            identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        updates = {key: value for key, value in payload.model_dump(exclude_unset=True).items() if value is not None}
        if not updates:
            raise HTTPException(400, {"code": "EMPTY_CORRECTION", "message": "Provide category and/or txn_type."})
        assignments = ", ".join(f"{key}=?" for key in updates) + ", user_corrected=1"
        with transaction(cfg.database_path) as conn:
            result = conn.execute(f"UPDATE transactions SET {assignments} WHERE id=? AND profile_id=?",
                                  [*updates.values(), transaction_id, profile_id])
            if result.rowcount != 1:
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Transaction not found."})
            _refresh_analytics(conn, profile_id)
            return _transaction_json(conn.execute("SELECT * FROM transactions WHERE id=? AND profile_id=?", (transaction_id, profile_id)).fetchone())

    @app.get("/api/v1/summary")
    def summary(profile_id: int, month: str, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        try:
            if len(month) != 7 or date.fromisoformat(month + "-01").strftime("%Y-%m") != month:
                raise ValueError
        except ValueError as exc:
            raise HTTPException(400, {"code": "INVALID_MONTH", "message": "month must use YYYY-MM."}) from exc
        conn = connect(cfg.database_path)
        try:
            result = compute_summary(conn, profile_id, month=month)
            return {k: v for k, v in result.items() if not k.startswith("_")}
        finally:
            conn.close()

    @app.get("/api/v1/metrics")
    def metrics():
        if not cfg.metrics_path.is_file():
            raise HTTPException(404, {"code": "METRICS_NOT_FOUND", "message": "No saved evaluation metrics are available."})
        try:
            result = json.loads(cfg.metrics_path.read_text(encoding="utf-8"))
            if not isinstance(result, dict):
                raise ValueError("metrics root must be a JSON object")
            return result
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            raise HTTPException(500, {"code": "INVALID_METRICS", "message": "Saved metrics could not be read."}) from exc

    def _analytics_bounds(start: str | None, end: str | None) -> None:
        for value in (start, end):
            if value:
                try:
                    if date.fromisoformat(value).isoformat() != value:
                        raise ValueError
                except ValueError as exc:
                    raise HTTPException(400, {"code": "INVALID_DATE", "message": "Date filters must use YYYY-MM-DD."}) from exc
        if start and end and start > end:
            raise HTTPException(400, {"code": "INVALID_DATE_RANGE", "message": "The from date must not be after the to date."})

    def _analytics_range(start: str | None, end: str | None) -> dict:
        return {"range": {"from": start, "to": end}} if start or end else {}

    @app.get("/api/v1/analytics")
    def analytics(profile_id: int, start: str | None = Query(default=None, alias="from"),
                  end: str | None = Query(default=None, alias="to"),
                  horizon: int = Query(default=3, ge=1, le=24),
                  identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        _analytics_bounds(start, end)
        with transaction(cfg.database_path) as conn:
            _refresh_analytics(conn, profile_id, start, end, horizon)
            recurring = [dict(r) for r in conn.execute("SELECT * FROM recurring_series WHERE profile_id=? ORDER BY id", (profile_id,))]
            anomalies = [dict(r) for r in conn.execute("SELECT * FROM anomalies WHERE profile_id=? ORDER BY id", (profile_id,))]
            forecasts = [dict(r) for r in conn.execute("SELECT * FROM forecasts WHERE profile_id=? ORDER BY target_month", (profile_id,))]
            insights = [{**dict(r), "evidence_transaction_ids": json.loads(r["evidence_transaction_ids"])} for r in conn.execute("SELECT * FROM insights WHERE profile_id=? ORDER BY id", (profile_id,))]
            return {"profile_id": profile_id, "recurring": recurring, "anomalies": anomalies,
                    "forecasts": forecasts, "insights": insights, **_analytics_range(start, end)}

    @app.get("/api/v1/recurring")
    def recurring(profile_id: int, start: str | None = Query(default=None, alias="from"),
                  end: str | None = Query(default=None, alias="to"),
                  identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id); _analytics_bounds(start, end)
        with transaction(cfg.database_path) as conn:
            _refresh_analytics(conn, profile_id, start, end)
            return {"profile_id": profile_id, "items": [dict(r) for r in conn.execute("SELECT * FROM recurring_series WHERE profile_id=?", (profile_id,))], **_analytics_range(start, end)}

    @app.get("/api/v1/anomalies")
    def anomalies(profile_id: int, start: str | None = Query(default=None, alias="from"),
                  end: str | None = Query(default=None, alias="to"),
                  identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id); _analytics_bounds(start, end)
        with transaction(cfg.database_path) as conn:
            _refresh_analytics(conn, profile_id, start, end)
            return {"profile_id": profile_id, "items": [dict(r) for r in conn.execute("SELECT * FROM anomalies WHERE profile_id=?", (profile_id,))], **_analytics_range(start, end)}

    @app.get("/api/v1/forecast")
    def forecasts(profile_id: int, start: str | None = Query(default=None, alias="from"),
                  end: str | None = Query(default=None, alias="to"),
                  horizon: int = Query(default=3, ge=1, le=24),
                  identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id); _analytics_bounds(start, end)
        with transaction(cfg.database_path) as conn:
            _refresh_analytics(conn, profile_id, start, end, horizon)
            return {"profile_id": profile_id, "items": [dict(r) for r in conn.execute("SELECT * FROM forecasts WHERE profile_id=?", (profile_id,))], **_analytics_range(start, end)}

    @app.get("/api/v1/insights")
    def insights(profile_id: int, start: str | None = Query(default=None, alias="from"),
                 end: str | None = Query(default=None, alias="to"),
                 identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id); _analytics_bounds(start, end)
        with transaction(cfg.database_path) as conn:
            _refresh_analytics(conn, profile_id, start, end)
            rows = conn.execute("SELECT * FROM insights WHERE profile_id=?", (profile_id,)).fetchall()
            return {"profile_id": profile_id, "items": [{**dict(r), "evidence_transaction_ids": json.loads(r["evidence_transaction_ids"])} for r in rows], **_analytics_range(start, end)}

    @app.get("/api/v1/independent-insights")
    def independent_insights(profile_id: int, identity: Principal = Depends(principal)):
        """Run the separate, deterministic financial analytics insight engine without mutating profile data."""
        profile_id = profile_scope(identity, profile_id)
        conn = connect(cfg.database_path)
        try:
            rows = conn.execute(
                """SELECT id,direction,amount_paise,currency,txn_date,merchant_raw,
                          merchant_norm,reference_id,extraction_confidence,category,
                          txn_type,category_confidence
                   FROM transactions WHERE profile_id=? ORDER BY txn_date,id""",
                (profile_id,),
            ).fetchall()

            if not rows:
                return {
                    "profile_id": profile_id,
                    "insights": [],
                    "summary": {
                        "input_transactions": 0,
                        "processed_transactions": 0,
                        "primary_transactions": 0,
                        "recurring_series": 0,
                        "anomalies": 0,
                        "insights": 0,
                    },
                    "evidence_transactions": [],
                }

            id_mapping: dict[str, int] = {}
            engine_rows = []
            for row in rows:
                engine_id = f"txn:{row['id']}"
                id_mapping[engine_id] = row["id"]
                engine_rows.append({
                    "email_id": engine_id,
                    "direction": row["direction"],
                    "amount_paise": int(row["amount_paise"]),
                    "currency": row["currency"] or "INR",
                    "txn_date": row["txn_date"],
                    "merchant_raw": row["merchant_raw"] or "",
                    "merchant_norm": row["merchant_norm"] or "",
                    "reference_id": row["reference_id"],
                    "extraction_confidence": row["extraction_confidence"] or 0.0,
                    "category": row["category"],
                    "txn_type": row["txn_type"],
                    "category_confidence": row["category_confidence"] or 0.0,
                })

            try:
                result = run_independent_insights(engine_rows)
            except Exception:
                raise HTTPException(
                    503,
                    {"code": "INDEPENDENT_ANALYTICS_UNAVAILABLE", "message": "Independent financial analytics insights are temporarily unavailable."},
                ) from None

            translated = []
            for insight in result.get("insights", []):
                evidence_ids = list(getattr(insight, "evidence_transaction_ids", []) or [])
                if not evidence_ids or any(value not in id_mapping for value in evidence_ids):
                    continue
                translated.append({
                    "kind": insight.kind,
                    "text": insight.text,
                    "evidence_transaction_ids": [id_mapping[value] for value in evidence_ids],
                })

            evidence_ids = sorted({eid for item in translated for eid in item["evidence_transaction_ids"]})
            evidence_transactions = []
            if evidence_ids:
                placeholders = ",".join("?" for _ in evidence_ids)
                evidence_rows = conn.execute(
                    "SELECT id,txn_date,direction,amount_paise,currency,category,merchant_norm,merchant_raw "
                    "FROM transactions WHERE profile_id=? AND id IN (" + placeholders + ") "
                    "ORDER BY txn_date,id",
                    [profile_id, *evidence_ids],
                ).fetchall()
                evidence_transactions = [
                    {
                        "id": row["id"],
                        "txn_date": row["txn_date"],
                        "direction": row["direction"],
                        "amount_paise": row["amount_paise"],
                        "currency": row["currency"],
                        "category": row["category"],
                        "merchant": row["merchant_norm"] or row["merchant_raw"] or "Merchant unavailable",
                    }
                    for row in evidence_rows
                ]

            summary = dict(result.get("summary") or {})
            summary["insights"] = len(translated)
            return {
                "profile_id": profile_id,
                "insights": translated,
                "summary": summary,
                "evidence_transactions": evidence_transactions,
            }
        finally:
            conn.close()

    @app.get("/api/v1/export/transactions.csv")
    def export_transactions(profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id); conn = connect(cfg.database_path)
        try:
            rows = conn.execute("SELECT * FROM transactions WHERE profile_id=? ORDER BY txn_date,id", (profile_id,)).fetchall()
            stream = io.StringIO()
            columns = list(rows[0].keys()) if rows else ["id","profile_id","txn_date","direction","amount_paise","currency","merchant_norm","category","txn_type"]
            writer = csv.DictWriter(stream, fieldnames=columns); writer.writeheader(); writer.writerows([dict(row) for row in rows])
            return Response(stream.getvalue(), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=transactions.csv"})
        finally: conn.close()

    @app.delete("/api/v1/profiles/{profile_id}/data")
    def delete_profile_data(profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        with transaction(cfg.database_path) as conn:
            if not conn.execute("SELECT 1 FROM profiles WHERE id=?", (profile_id,)).fetchone():
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Profile not found."})
            # Sessions are revoked before the row is removed; the foreign key also
            # cascades, so no credential can survive profile deletion.
            revoke_profile_sessions(conn, profile_id)
            conn.execute("DELETE FROM profiles WHERE id=?", (profile_id,))
        return {"profile_id": profile_id, "deleted": True}

    @app.get("/api/v1/ingestion-runs")
    def list_ingestion_runs(profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        conn = connect(cfg.database_path)
        try:
            rows = conn.execute(
                "SELECT * FROM ingestion_runs WHERE profile_id=? ORDER BY id DESC",
                (profile_id,),
            ).fetchall()
            return {"profile_id": profile_id, "items": [serialize_run(conn, profile_id, r) for r in rows]}
        finally:
            conn.close()

    @app.get("/api/v1/ingestion-runs/{run_id}")
    def get_ingestion_run(run_id: int, profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        conn = connect(cfg.database_path)
        try:
            row = conn.execute(
                "SELECT * FROM ingestion_runs WHERE id=? AND profile_id=?",
                (run_id, profile_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Ingestion run not found."})
            return serialize_run(conn, profile_id, row, include_emails=True)
        finally:
            conn.close()

    @app.post("/api/v1/ingestion-runs/{run_id}/retry")
    def retry_ingestion_run(run_id: int, payload: IngestionRunRetryRequest, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, payload.profile_id)
        now = utc_now()
        now_iso = iso_utc(now)
        replay_items: list[tuple[RawEmail, str]] = []
        for item in payload.emails:
            raw = RawEmail(**item.model_dump())
            replay_items.append((raw, canonical_email_hash(raw)))
        if not replay_items:
            meta_conn = connect(cfg.database_path)
            try:
                run_meta = meta_conn.execute(
                    "SELECT source_type FROM ingestion_runs WHERE id=? AND profile_id=?",
                    (run_id, profile_id),
                ).fetchone()
            finally:
                meta_conn.close()
            if run_meta is not None and run_meta["source_type"] == "gmail":
                try:
                    replay_items = [
                        (raw, canonical_email_hash(raw))
                        for raw in gmail_load_replay_emails(cfg.database_path, cfg, profile_id, run_id)
                    ]
                except GmailServiceError as exc:
                    raise _gmail_http(exc) from None
        replay_by_id: dict[str, tuple[RawEmail, str]] = {}
        for raw, digest in replay_items:
            if raw.message_id in replay_by_id and replay_by_id[raw.message_id][1] != digest:
                raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT", "message": "This message_id has different content in the same request."})
            replay_by_id[raw.message_id] = (raw, digest)

        # Recover stale claims and inspect retryable emails in a short transaction.
        with transaction(cfg.database_path) as conn:
            run_row = conn.execute(
                "SELECT * FROM ingestion_runs WHERE id=? AND profile_id=?",
                (run_id, profile_id),
            ).fetchone()
            if run_row is None:
                raise HTTPException(404, {"code": "NOT_FOUND", "message": "Ingestion run not found."})
            recover_stale_claims(conn, profile_id, now=now)
            retry_candidates = conn.execute(
                """SELECT * FROM emails
                   WHERE profile_id=? AND run_id=? AND processing_status='FAILED' AND retryable=1
                   ORDER BY id""",
                (profile_id, run_id),
            ).fetchall()

        to_process: list[tuple[sqlite3.Row, RawEmail, str]] = []
        for email_row in retry_candidates:
            msg_id = email_row["source_message_id"]
            replay = replay_by_id.get(msg_id)
            if not replay:
                continue
            raw, digest = replay
            if digest != email_row["content_hash"]:
                raise HTTPException(409, {"code": "IDEMPOTENCY_CONFLICT", "message": "Replay content does not match the original source_message_id hash."})
            next_retry = parse_utc(email_row["next_retry_at"])
            if not payload.force and next_retry is not None and next_retry > now:
                continue
            to_process.append((email_row, raw, digest))

            # Run email processing in memory outside the SQLite write lock.
        email_processing_results: list[tuple[sqlite3.Row, RawEmail, str, EmailProcessingResult]] = []
        for email_row, raw, digest in to_process:
            try:
                res = process_raw_email(raw)
            except Exception:
                res = EmailProcessingResult("FAILED", "FAILED", None, None, error_code="PROCESSING_FAILURE")
            email_processing_results.append((email_row, raw, digest, res))

        with transaction(cfg.database_path) as conn:
            run_row = conn.execute("SELECT * FROM ingestion_runs WHERE id=? AND profile_id=?", (run_id, profile_id)).fetchone()
            created_delta = 0
            for email_row, raw, digest, res in email_processing_results:
                _, txn_id, _, _ = apply_email_result(
                    conn,
                    profile_id=profile_id,
                    run_id=run_id,
                    raw=raw,
                    digest=digest,
                    result=res,
                    existing=email_row,
                    now=now,
                )
                if txn_id is not None:
                    created_delta += 1

            analytics_status = run_row["analytics_status"]
            analytics_error = run_row["analytics_error_code"]
            if created_delta > 0 or analytics_status in {"PENDING", "FAILED"}:
                analytics_status, analytics_error = run_analytics_finalization(conn, profile_id, run_id)

            counts = conn.execute(
                """SELECT
                     SUM(processing_status='FAILED') AS failed,
                     SUM(processing_status='FAILED' AND retryable=1) AS retryable,
                     SUM(processing_status='FAILED' AND needs_source_replay=1) AS needs_replay,
                     SUM(processing_status='NEEDS_REVIEW') AS needs_review
                   FROM emails WHERE profile_id=? AND run_id=?""",
                (profile_id, run_id),
            ).fetchone()
            failed_n = counts["failed"] or 0
            retryable_n = counts["retryable"] or 0
            needs_replay_n = counts["needs_replay"] or 0
            needs_review_n = counts["needs_review"] or 0
            total_created = run_row["transactions_created"] + created_delta
            new_status = aggregate_run_status(
                transactions_created=total_created,
                duplicates_skipped=run_row["emails_skipped_duplicate"],
                needs_review=needs_review_n,
                failed=failed_n,
                retryable=retryable_n,
                analytics_status=analytics_status,
            )
            conn.execute(
                """UPDATE ingestion_runs
                   SET finished_at=?, transactions_created=?,
                       emails_failed=?, emails_retryable=?, emails_needs_replay=?,
                       status=?, last_error_code=?
                   WHERE id=? AND profile_id=?""",
                (
                    now_iso, total_created,
                    failed_n, retryable_n, needs_replay_n,
                    new_status, analytics_error,
                    run_id, profile_id,
                ),
            )
            updated_row = conn.execute("SELECT * FROM ingestion_runs WHERE id=? AND profile_id=?", (run_id, profile_id)).fetchone()
            return serialize_run(conn, profile_id, updated_row, include_emails=True)

    @app.post("/api/v1/chat/query")
    def chat_query(payload: ChatQueryRequest, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, payload.profile_id)
        conn = connect(cfg.database_path)
        try:
            return answer_chat_query(
                conn,
                profile_id,
                payload.question,
                req_from=payload.from_date,
                req_to=payload.to_date,
            )
        finally:
            conn.close()

    @app.get("/api/v1/auth/gmail/status")
    def gmail_status(profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        return gmail_connection_status(cfg.database_path, cfg, profile_id)

    @app.get("/api/v1/auth/gmail/start")
    def gmail_start(profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        try:
            return gmail_start_oauth(cfg.database_path, cfg, profile_id)
        except GmailServiceError as exc:
            raise _gmail_http(exc) from None

    @app.get("/api/v1/auth/gmail/callback")
    def gmail_callback(state: str | None = None, code: str | None = None, error: str | None = None):
        try:
            result = gmail_handle_callback(cfg.database_path, cfg, state=state, code=code, error=error)
        except GmailServiceError as exc:
            return Response(
                _oauth_page(False, "Gmail connection failed. You can close this window and try again."),
                status_code=exc.status_code,
                media_type="text/html",
            )
        return Response(
            _oauth_page(True, f"Gmail connected for profile #{result['profile_id']}. You can close this window."),
            media_type="text/html",
        )

    @app.post("/api/v1/import/gmail")
    async def import_gmail(request: Request, profile_id: int | None = None,
                           identity: Principal = Depends(principal)):
        if not gmail_gate_status(cfg)["enabled"]:
            raise HTTPException(501, {"code": "DISABLED", "message": "Email-provider import is disabled in this build."})
        if profile_id is None:
            try:
                body = await request.json()
            except (ValueError, TypeError):
                body = {}
            candidate = body.get("profile_id") if isinstance(body, dict) else None
            if not isinstance(candidate, int) or isinstance(candidate, bool) or candidate <= 0:
                raise HTTPException(422, {"code": "INVALID_REQUEST", "message": "profile_id is required."})
            profile_id = candidate
        profile_id = profile_scope(identity, profile_id)
        try:
            return await asyncio.to_thread(sync_gmail, cfg.database_path, cfg, profile_id)
        except GmailServiceError as exc:
            raise _gmail_http(exc) from None

    @app.post("/api/v1/auth/gmail/disconnect")
    def gmail_disconnect_route(profile_id: int, identity: Principal = Depends(principal)):
        profile_id = profile_scope(identity, profile_id)
        return gmail_disconnect(cfg.database_path, cfg, profile_id)

    @app.post("/api/v1/import/mbox")
    def disabled_mbox_import():
        raise HTTPException(501, {"code": "DISABLED", "message": "Email-provider import is disabled in this build."})

    return app


app = create_app()
