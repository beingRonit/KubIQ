"""Profile-scoped bridge from SQLite transaction rows to the financial analytics pipeline."""
from __future__ import annotations

import json
import math
import re
import sqlite3
from collections import defaultdict
from datetime import date
from pathlib import Path

from pipeline.shared.contracts import Txn
from pipeline.financial_analytics.src import pipeline_analytics
from pipeline.financial_analytics.src.models import categorise as categorise_module


_CATEGORIES = {
    "Groceries", "Food", "Travel", "Shopping", "Utilities", "Subscriptions",
    "EMI_Loan", "Health", "Other", "Transfer",
}
_TYPES = {
    "SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION", "EMI",
    "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER",
}
_ISO_MONTH = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
_ANALYTICS_MODEL = Path(__file__).resolve().parents[2] / "pipeline" / "financial_analytics" / "models" / "categorise.joblib"


class AnalyticsIntegrationError(ValueError):
    """A financial analytics result cannot be safely mapped to the existing database schema."""


def _configure_category_model() -> None:
    # The financial analytics pipeline may be run standalone or from the
    # repository root. Point the existing loader at its canonical artifact.
    if _ANALYTICS_MODEL.is_file() and categorise_module._pipe is None:
        categorise_module.MODEL_PATH = _ANALYTICS_MODEL


def _to_analytics_txn(row: sqlite3.Row) -> Txn:
    reference_id = row["reference_id"]
    if reference_id:
        # A sender domain is the narrowest available issuer namespace. It is
        # not promoted to BANK/UPI/MERCHANT source-kind evidence.
        domain = (row["sender_domain"] or "").strip().lower()
        reference_id = f"{domain}:{reference_id}" if domain else f"transaction-{row['id']}:{reference_id}"
    txn = Txn(
        email_id=str(row["id"]),
        direction=row["direction"],
        amount_paise=row["amount_paise"],
        currency=row["currency"],
        txn_date=row["txn_date"],
        merchant_raw=row["merchant_raw"],
        merchant_norm=row["merchant_norm"],
        reference_id=reference_id,
        extraction_confidence=row["extraction_confidence"] or 0.0,
        snippet=None,
        category=row["category"],
        txn_type=row["txn_type"],
        category_confidence=row["category_confidence"] or 0.0,
    )
    txn.profile_id = row["profile_id"]
    txn.transaction_id = row["id"]
    txn.user_corrected = bool(row["user_corrected"])
    txn.preserve_category = txn.user_corrected or (
        row["email_processing_status"] == "COMPLETED"
        and row["email_error_code"] is None
    )
    txn.source_kind = None
    return txn


def _validate_result(result: dict, id_to_db: dict[str, int]) -> None:
    if set(result) != {"txns", "series", "anomalies", "forecast", "insights"}:
        raise AnalyticsIntegrationError("analytics pipeline returned an unexpected result shape")
    txns = result["txns"]
    if not isinstance(txns, list) or len(txns) != len(id_to_db):
        raise AnalyticsIntegrationError("analytics transaction result count does not match its input")
    seen: set[str] = set()
    groups: dict[int, list] = defaultdict(list)
    for txn in txns:
        eid = getattr(txn, "email_id", None)
        if eid not in id_to_db or eid in seen:
            raise AnalyticsIntegrationError("analytics transaction identifiers are missing or duplicated")
        seen.add(eid)
        if txn.category not in _CATEGORIES or txn.txn_type not in _TYPES:
            raise AnalyticsIntegrationError("analytics returned a taxonomy value outside the shared contract")
        if txn.direction not in {"CREDIT", "DEBIT"}:
            raise AnalyticsIntegrationError("analytics returned an invalid transaction direction")
        for field in ("amount_paise", "is_primary", "counts_in_totals", "dedup_group"):
            value = getattr(txn, field, None)
            if isinstance(value, bool) or not isinstance(value, int):
                raise AnalyticsIntegrationError(f"analytics returned an invalid {field}")
        if txn.is_primary not in (0, 1) or txn.counts_in_totals not in (0, 1):
            raise AnalyticsIntegrationError("analytics returned invalid primary/totals flags")
        confidence = getattr(txn, "category_confidence", None)
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not math.isfinite(float(confidence)):
            raise AnalyticsIntegrationError("analytics returned invalid category confidence")
        groups[txn.dedup_group].append(txn)
        refund_of = getattr(txn, "refund_of", None)
        if refund_of is not None and refund_of not in id_to_db:
            raise AnalyticsIntegrationError("analytics returned a refund link outside the profile")
    if seen != set(id_to_db):
        raise AnalyticsIntegrationError("analytics omitted one or more source transactions")
    for members in groups.values():
        if sum(member.is_primary for member in members) != 1:
            raise AnalyticsIntegrationError("analytics dedup group does not have exactly one primary")
        signatures = {(m.direction, m.amount_paise, m.currency) for m in members}
        if len(signatures) != 1:
            raise AnalyticsIntegrationError("analytics grouped transactions with conflicting direction, amount, or currency")

    for series in result["series"]:
        ids = getattr(series, "txn_email_ids", None)
        if not isinstance(ids, list) or not ids or any(i not in id_to_db for i in ids):
            raise AnalyticsIntegrationError("analytics recurring series contains an invalid member reference")
        if len(ids) != len(set(ids)):
            raise AnalyticsIntegrationError("analytics recurring series contains duplicate members")
        if series.period not in {"WEEKLY", "MONTHLY", "QUARTERLY", "ANNUAL"}:
            raise AnalyticsIntegrationError("analytics returned an unsupported recurring period")
        if isinstance(series.typical_amount_paise, bool) or not isinstance(series.typical_amount_paise, int):
            raise AnalyticsIntegrationError("analytics returned an invalid recurring amount")

    for anomaly in result["anomalies"]:
        if anomaly.email_id not in id_to_db or anomaly.kind not in {
            "AMOUNT_SPIKE", "NEW_MERCHANT", "UNUSUAL_FREQUENCY", "BILL_INCREASE",
        }:
            raise AnalyticsIntegrationError("analytics returned an invalid anomaly reference or type")
        if not math.isfinite(float(anomaly.score)):
            raise AnalyticsIntegrationError("analytics returned an invalid anomaly score")

    for item in result["forecast"]:
        if not _ISO_MONTH.fullmatch(item.month) or item.target not in {"expense", "net"}:
            raise AnalyticsIntegrationError("analytics returned an invalid forecast period or target")
        if isinstance(item.value_paise, bool) or not isinstance(item.value_paise, int):
            raise AnalyticsIntegrationError("analytics returned a non-integer-paise forecast")

    for item in result["insights"]:
        evidence = item.evidence_transaction_ids
        if not evidence or any(eid not in id_to_db for eid in evidence):
            raise AnalyticsIntegrationError("analytics insight evidence is missing or outside the profile")


def _validate_range(start: str | None, end: str | None) -> None:
    for value in (start, end):
        if value is not None:
            try:
                if date.fromisoformat(value).isoformat() != value:
                    raise ValueError
            except ValueError as exc:
                raise AnalyticsIntegrationError("Analytics date bounds must use YYYY-MM-DD") from exc
    if start and end and start > end:
        raise AnalyticsIntegrationError("Analytics date range start must not be after end")


def recompute_profile_analytics(
    conn: sqlite3.Connection,
    profile_id: int,
    *,
    start: str | None = None,
    end: str | None = None,
    horizon: int = 3,
) -> dict:
    """Recompute one profile's analytics and replace its persisted result cache atomically.

    The caller owns the SQLite write transaction. Result tables are a current
    profile cache, not historical snapshots; a date-filtered request replaces
    that cache with results for the requested interval.
    """
    _validate_range(start, end)
    if isinstance(horizon, bool) or not isinstance(horizon, int) or not 1 <= horizon <= 24:
        raise AnalyticsIntegrationError("Forecast horizon must be an integer from 1 to 24 months")

    clauses = ["profile_id=?"]
    params: list[object] = [profile_id]
    if start:
        clauses.append("txn_date>=?")
        params.append(start)
    if end:
        clauses.append("txn_date<=?")
        params.append(end)
    rows = conn.execute(
        """SELECT t.*,e.processing_status AS email_processing_status,
                  e.last_error_code AS email_error_code,e.sender_domain AS sender_domain
           FROM transactions AS t LEFT JOIN emails AS e ON e.id=t.email_id
           WHERE """ + " AND ".join("t." + clause for clause in clauses) + " ORDER BY t.txn_date,t.id",
        params,
    ).fetchall()

    currencies = {row["currency"] for row in rows}
    if currencies - {"INR"}:
        raise AnalyticsIntegrationError("analytics currency aggregation currently supports INR transactions only")

    txns = [_to_analytics_txn(row) for row in rows]
    id_to_db = {txn.email_id: txn.transaction_id for txn in txns}
    if len(id_to_db) != len(txns):
        raise AnalyticsIntegrationError("Database transaction identifiers are not unique within profile")

    _configure_category_model()
    result = pipeline_analytics.run_analytics(txns, horizon=horizon, allow_cross_source_fallback=False)
    _validate_result(result, id_to_db)

    # Replace all current profile results in the caller's transaction. Clearing
    # old group FKs first keeps the replacement safe under SQLite constraints.
    conn.execute("UPDATE transactions SET dedup_group_id=NULL WHERE profile_id=?", (profile_id,))
    for table in ("recurring_series", "anomalies", "forecasts", "insights", "dedup_groups"):
        conn.execute(f"DELETE FROM {table} WHERE profile_id=?", (profile_id,))

    groups: dict[int, list] = defaultdict(list)
    for txn in result["txns"]:
        groups[txn.dedup_group].append(txn)
    group_ids: dict[int, int] = {}
    for group_key in sorted(groups):
        group_ids[group_key] = conn.execute(
            "INSERT INTO dedup_groups(profile_id) VALUES (?)", (profile_id,)
        ).lastrowid

    for txn in result["txns"]:
        transaction_id = id_to_db[txn.email_id]
        linked_email_id = getattr(txn, "refund_of", None)
        linked_transaction_id = id_to_db.get(linked_email_id) if linked_email_id else None
        conn.execute(
            """UPDATE transactions SET category=?,txn_type=?,category_confidence=?,
               dedup_group_id=?,is_primary=?,counts_in_totals=?,linked_txn_id=?
               WHERE id=? AND profile_id=?""",
            (
                txn.category, txn.txn_type, float(txn.category_confidence),
                group_ids[txn.dedup_group], txn.is_primary, txn.counts_in_totals,
                linked_transaction_id, transaction_id, profile_id,
            ),
        )
        conn.execute(
            """UPDATE emails SET processing_status='COMPLETED',last_error_code=NULL,
               processed_at=datetime('now') WHERE id=(SELECT email_id FROM transactions WHERE id=?)
               AND processing_status='NEEDS_REVIEW' AND last_error_code='CATEGORY_PENDING'""",
            (transaction_id,),
        )

    txn_by_id = {txn.email_id: txn for txn in result["txns"]}
    for series in result["series"]:
        members = [txn_by_id[eid] for eid in series.txn_email_ids]
        members.sort(key=lambda txn: (txn.txn_date, txn.email_id))
        first, last = members[0], members[-1]
        cur = conn.execute(
            """INSERT INTO recurring_series(profile_id,merchant_norm,period_type,typical_amount_paise,
               last_amount_paise,first_seen,last_seen,next_expected,occurrences,status,confidence)
               VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (
                profile_id, series.merchant_norm, series.period, series.typical_amount_paise,
                last.amount_paise, first.txn_date, last.txn_date, series.next_expected,
                len(members), series.status, None,
            ),
        )
        series_id = cur.lastrowid
        conn.executemany(
            "INSERT INTO recurring_members(series_id,transaction_id) VALUES (?,?)",
            [(series_id, id_to_db[member.email_id]) for member in members],
        )

    for anomaly in result["anomalies"]:
        reason = f"Flagged by the existing analytics {anomaly.kind} detector; score is its detector output."
        conn.execute(
            """INSERT INTO anomalies(profile_id,transaction_id,anomaly_type,method,score,reason)
               VALUES (?,?,?,?,?,?)""",
            (profile_id, id_to_db[anomaly.email_id], anomaly.kind, "ANOMALY_DETECTION", float(anomaly.score), reason),
        )

    for forecast in result["forecast"]:
        conn.execute(
            """INSERT INTO forecasts(profile_id,target_month,metric,model,predicted_paise)
               VALUES (?,?,?,?,?)""",
            (profile_id, forecast.month, forecast.target.upper(), forecast.model, forecast.value_paise),
        )

    for insight in result["insights"]:
        evidence_ids = [id_to_db[eid] for eid in insight.evidence_transaction_ids]
        conn.execute(
            """INSERT INTO insights(profile_id,kind,text,evidence_transaction_ids)
               VALUES (?,?,?,?)""",
            (profile_id, insight.kind, insight.text, json.dumps(evidence_ids, separators=(",", ":"))),
        )

    return result
