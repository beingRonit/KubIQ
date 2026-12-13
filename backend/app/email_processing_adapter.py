"""Backend adapter for the email-processing classifier and transaction extractor."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date
import math
import re
from typing import Literal

from pipeline.shared.contracts import ExtractedTxn, RawEmail, Txn
from pipeline.email_processing.src.extract.fields import extract_fields
from pipeline.email_processing.src.models.classify import classify_email


ProcessingStatus = Literal["COMPLETED", "NEEDS_REVIEW", "FAILED"]
ProcessingOutcome = Literal[
    "TRANSACTION",
    "NON_TRANSACTION",
    "INCOMPLETE_EXTRACTION",
    "DISAGREEMENT",
    "FAILED",
]
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_MAX_SQLITE_INTEGER = 9_223_372_036_854_775_807


@dataclass(frozen=True)
class EmailProcessingResult:
    outcome: ProcessingOutcome
    processing_status: ProcessingStatus
    is_transaction: bool | None
    classifier_score: float | None
    transaction: Txn | None = None
    error_code: str | None = None


def _failed(code: str, is_transaction: bool | None = None, score: float | None = None) -> EmailProcessingResult:
    return EmailProcessingResult("FAILED", "FAILED", is_transaction, score, error_code=code)


def _incomplete(code: str, is_transaction: bool, score: float) -> EmailProcessingResult:
    return EmailProcessingResult("INCOMPLETE_EXTRACTION", "NEEDS_REVIEW", is_transaction, score, error_code=code)


def _valid_extraction(message_id: str, value: ExtractedTxn) -> str | None:
    if value.email_id != message_id:
        return "SOURCE_ID_MISMATCH"
    if value.direction not in {"CREDIT", "DEBIT"}:
        return "INVALID_DIRECTION"
    if isinstance(value.amount_paise, bool) or not isinstance(value.amount_paise, int):
        return "INVALID_AMOUNT"
    if value.amount_paise <= 0 or value.amount_paise > _MAX_SQLITE_INTEGER:
        return "INVALID_AMOUNT"
    if not _CURRENCY.fullmatch(value.currency):
        return "INVALID_CURRENCY"
    try:
        if date.fromisoformat(value.txn_date).isoformat() != value.txn_date:
            return "INVALID_DATE"
    except (TypeError, ValueError):
        return "INVALID_DATE"
    if isinstance(value.extraction_confidence, bool) or not isinstance(value.extraction_confidence, (int, float)):
        return "INVALID_EXTRACTION_CONFIDENCE"
    if not math.isfinite(float(value.extraction_confidence)):
        return "INVALID_EXTRACTION_CONFIDENCE"
    return None


def process_raw_email(email: RawEmail) -> EmailProcessingResult:
    """Classify and extract one in-memory RawEmail; never logs or persists its text."""
    message = asdict(email)

    try:
        classification = classify_email(message)
    except Exception:
        return _failed("CLASSIFIER_FAILURE")

    if (
        not isinstance(classification, tuple)
        or len(classification) != 2
        or not isinstance(classification[0], bool)
        or isinstance(classification[1], bool)
        or not isinstance(classification[1], (int, float))
    ):
        return _failed("INVALID_CLASSIFIER_OUTPUT")

    is_transaction, raw_score = classification
    score = float(raw_score)
    if not math.isfinite(score) or not 0.0 <= score <= 1.0:
        return _failed("INVALID_CLASSIFIER_OUTPUT", is_transaction)

    # Run the extractor for negative predictions as a diagnostic cross-check:
    # a positive extraction must be surfaced for review instead of silently lost.
    try:
        extracted = extract_fields(message)
    except Exception:
        return _failed("EXTRACTOR_FAILURE", is_transaction, score)

    if extracted is None:
        if is_transaction:
            return _incomplete("EXTRACTION_INCOMPLETE", True, score)
        return EmailProcessingResult("NON_TRANSACTION", "COMPLETED", False, score)

    if not isinstance(extracted, ExtractedTxn):
        return _incomplete("INVALID_EXTRACTED_FIELDS", is_transaction, score)

    if not is_transaction:
        return EmailProcessingResult(
            "DISAGREEMENT", "NEEDS_REVIEW", False, score, error_code="CLASSIFIER_EXTRACTOR_DISAGREEMENT"
        )

    invalid_reason = _valid_extraction(email.message_id, extracted)
    if invalid_reason:
        return _incomplete(invalid_reason, True, score)

    # Email processing does not emit category/type. Use the shared Txn defaults
    # explicitly, mark the row for review, and keep it out of financial totals
    # until financial analytics maps it.
    try:
        transaction = Txn(**dict(extracted))
    except (TypeError, ValueError):
        return _incomplete("INVALID_EXTRACTED_FIELDS", True, score)
    return EmailProcessingResult(
        "TRANSACTION", "NEEDS_REVIEW", True, score, transaction=transaction, error_code="CATEGORY_PENDING"
    )
