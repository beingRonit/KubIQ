"""Durable ingestion-run tracking, bounded retry, stale-claim recovery, and source replay."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from pipeline.shared.contracts import RawEmail

from .email_processing_adapter import EmailProcessingResult, process_raw_email
from .financial_analytics_service import AnalyticsIntegrationError, recompute_profile_analytics

MAX_ATTEMPTS = 3
LEASE_SECONDS = 300
BACKOFF_SECONDS = (0, 5, 30)

TRANSIENT_ERROR_CODES = frozenset({
    "CLASSIFIER_FAILURE",
    "EXTRACTOR_FAILURE",
    "PROCESSING_FAILURE",
    "DB_PERSISTENCE_FAILURE",
    "ANALYTICS_FAILURE",
    "STALE_CLAIM_EXPIRED",
})


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            return parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except ValueError:
        return None


def compute_backoff_seconds(attempt_count: int) -> int:
    if attempt_count <= 1:
        return BACKOFF_SECONDS[0]
    idx = min(attempt_count - 1, len(BACKOFF_SECONDS) - 1)
    return BACKOFF_SECONDS[idx]


def canonical_email_hash(raw: RawEmail) -> str:
    content = json.dumps(
        {
            "message_id": raw.message_id,
            "sender_domain": raw.sender_domain,
            "received_at": raw.received_at,
            "subject": raw.subject,
            "body_text": raw.body_text,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def recover_stale_claims(
    conn: sqlite3.Connection,
    profile_id: int,
    *,
    now: datetime | None = None,
) -> int:
    """Expire stale PROCESSING claims so crashed workers never wedge records."""
    now = now or utc_now()
    now_iso = iso_utc(now)
    stale = conn.execute(
        """SELECT id, attempt_count FROM emails
           WHERE profile_id=? AND processing_status='PROCESSING'
             AND claim_expires_at IS NOT NULL AND claim_expires_at <= ?""",
        (profile_id, now_iso),
    ).fetchall()
    recovered = 0
    for row in stale:
        is_retryable = int(row["attempt_count"] < MAX_ATTEMPTS)
        next_retry = iso_utc(now + timedelta(seconds=compute_backoff_seconds(row["attempt_count"]))) if is_retryable else None
        conn.execute(
            """UPDATE emails
               SET processing_status='FAILED',
                   last_error_code='STALE_CLAIM_EXPIRED',
                   retryable=?,
                   needs_source_replay=?,
                   next_retry_at=?,
                   claim_expires_at=NULL,
                   claimed_by=NULL
               WHERE id=? AND profile_id=? AND processing_status='PROCESSING'""",
            (is_retryable, is_retryable, next_retry, row["id"], profile_id),
        )
        recovered += 1
    return recovered


def aggregate_run_status(
    *,
    transactions_created: int,
    duplicates_skipped: int,
    needs_review: int,
    failed: int,
    retryable: int,
    analytics_status: str,
) -> str:
    if analytics_status in {"PENDING", "FAILED"}:
        return "RETRYABLE" if (failed == 0 and needs_review == 0) else "PARTIAL"
    if failed > 0 or needs_review > 0 or retryable > 0:
        return "PARTIAL" if (transactions_created > 0 or duplicates_skipped > 0 or retryable > 0) else "FAILED"
    return "COMPLETED"


def _is_transient_failure(error_code: str | None, attempt_count: int) -> bool:
    return bool(error_code in TRANSIENT_ERROR_CODES and attempt_count < MAX_ATTEMPTS)


def apply_email_result(
    conn: sqlite3.Connection,
    *,
    profile_id: int,
    run_id: int,
    raw: RawEmail,
    digest: str,
    result: EmailProcessingResult,
    existing: sqlite3.Row | None,
    now: datetime,
) -> tuple[str, int | None, bool, bool]:
    """Persist one email's processing outcome without storing raw body text.

    Returns (final_status, transaction_id, is_retryable, needs_replay).
    """
    now_iso = iso_utc(now)
    attempt_count = (existing["attempt_count"] + 1) if existing else 1
    is_failed = result.processing_status == "FAILED"
    is_retryable = is_failed and _is_transient_failure(result.error_code, attempt_count)
    needs_replay = is_retryable
    next_retry = (
        iso_utc(now + timedelta(seconds=compute_backoff_seconds(attempt_count)))
        if is_retryable else None
    )
    processed_at = None if is_failed else now_iso

    if existing:
        email_id = existing["id"]
        conn.execute(
            """UPDATE emails
               SET is_transaction=?, classifier_score=?, processing_status=?,
                   attempt_count=?, last_attempt_at=?, next_retry_at=?,
                   last_error_code=?, processed_at=?, run_id=?,
                   retryable=?, needs_source_replay=?,
                   claim_expires_at=NULL, claimed_by=NULL
               WHERE id=? AND profile_id=?""",
            (
                None if result.is_transaction is None else int(result.is_transaction),
                result.classifier_score,
                result.processing_status,
                attempt_count,
                now_iso,
                next_retry,
                result.error_code,
                processed_at,
                run_id,
                int(is_retryable),
                int(needs_replay),
                email_id,
                profile_id,
            ),
        )
    else:
        email_id = conn.execute(
            """INSERT INTO emails(
                   profile_id, source_message_id, content_hash, sender_domain, received_at,
                   is_transaction, classifier_score, body_text, processing_status,
                   attempt_count, last_attempt_at, next_retry_at, last_error_code,
                   processed_at, run_id, retryable, needs_source_replay
               )
               VALUES (?,?,?,?,?,?,?,NULL,?,?,?,?,?,?,?,?,?)""",
            (
                profile_id, raw.message_id, digest, raw.sender_domain, raw.received_at,
                None if result.is_transaction is None else int(result.is_transaction),
                result.classifier_score, result.processing_status,
                attempt_count, now_iso, next_retry, result.error_code,
                processed_at, run_id, int(is_retryable), int(needs_replay),
            ),
        ).lastrowid

    transaction_id = None
    if result.transaction is not None:
        txn = result.transaction
        transaction_id = conn.execute(
            """INSERT INTO transactions(
                   profile_id, email_id, direction, amount_paise, currency, txn_date,
                   merchant_raw, merchant_norm, reference_id, category, txn_type,
                   counts_in_totals, extraction_confidence, category_confidence
               )
               VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?)""",
            (
                profile_id, email_id, txn.direction, txn.amount_paise, txn.currency,
                txn.txn_date, txn.merchant_raw, txn.merchant_norm, txn.reference_id,
                txn.category, txn.txn_type, txn.extraction_confidence, txn.category_confidence,
            ),
        ).lastrowid

    return result.processing_status, transaction_id, is_retryable, needs_replay


def run_analytics_finalization(conn: sqlite3.Connection, profile_id: int, run_id: int) -> tuple[str, str | None]:
    """Execute financial analytics analytics refresh for a run, recording recoverable failure if financial analytics fails."""
    try:
        recompute_profile_analytics(conn, profile_id)
        conn.execute(
            "UPDATE ingestion_runs SET analytics_status='COMPLETED', analytics_error_code=NULL WHERE id=? AND profile_id=?",
            (run_id, profile_id),
        )
        return "COMPLETED", None
    except AnalyticsIntegrationError:
        raise
    except Exception:
        conn.execute(
            """UPDATE ingestion_runs
               SET analytics_status='FAILED', analytics_error_code='ANALYTICS_FAILURE',
                   last_error_code='ANALYTICS_FAILURE'
               WHERE id=? AND profile_id=?""",
            (run_id, profile_id),
        )
        return "FAILED", "ANALYTICS_FAILURE"


def serialize_run(conn: sqlite3.Connection, profile_id: int, run_row: sqlite3.Row, *, include_emails: bool = False) -> dict:
    data = {
        "id": run_row["id"],
        "profile_id": run_row["profile_id"],
        "source_type": run_row["source_type"],
        "status": run_row["status"],
        "analytics_status": run_row["analytics_status"],
        "analytics_error_code": run_row["analytics_error_code"],
        "started_at": run_row["started_at"],
        "finished_at": run_row["finished_at"],
        "emails_seen": run_row["emails_seen"],
        "transactions_created": run_row["transactions_created"],
        "emails_skipped_filter": run_row["emails_skipped_filter"],
        "emails_skipped_otp": run_row["emails_skipped_otp"],
        "emails_skipped_duplicate": run_row["emails_skipped_duplicate"],
        "emails_rejected": run_row["emails_rejected"],
        "emails_retryable": run_row["emails_retryable"],
        "emails_failed": run_row["emails_failed"],
        "emails_needs_replay": run_row["emails_needs_replay"],
        "last_error_code": run_row["last_error_code"],
    }
    if include_emails:
        email_rows = conn.execute(
            """SELECT id, source_message_id, sender_domain, received_at, processing_status,
                      attempt_count, last_attempt_at, next_retry_at, last_error_code,
                      processed_at, retryable, needs_source_replay
               FROM emails
               WHERE profile_id=? AND run_id=?
               ORDER BY id""",
            (profile_id, run_row["id"]),
        ).fetchall()
        data["emails"] = [
            {
                **dict(r),
                "retryable": bool(r["retryable"]),
                "needs_source_replay": bool(r["needs_source_replay"]),
            }
            for r in email_rows
        ]
    return data
