
from datetime import date
from pipeline.financial_analytics.src.contracts import Txn


REQUIRED_FIELDS = {
    "email_id",
    "direction",
    "amount_paise",
    "txn_date",
}

VALID_DIRECTIONS = {"DEBIT", "CREDIT"}


def normalize_transaction(row):
    """
    Convert an independent transaction record into the
    existing financial analytics transaction contract.

    Input can originate from CSV, manual entry, APIs,
    or email processing extraction.
    """

    if not isinstance(row, dict):
        raise TypeError("Each transaction must be a dictionary.")

    missing = REQUIRED_FIELDS - row.keys()

    if missing:
        raise ValueError(
            f"Missing required transaction fields: {sorted(missing)}"
        )

    email_id = str(row["email_id"]).strip()

    if not email_id:
        raise ValueError("email_id cannot be empty.")

    direction = str(row["direction"]).strip().upper()

    if direction not in VALID_DIRECTIONS:
        raise ValueError(
            f"Invalid direction for {email_id}: {direction}"
        )

    try:
        amount_paise = int(row["amount_paise"])
    except (TypeError, ValueError):
        raise ValueError(
            f"Invalid amount_paise for {email_id}"
        )

    if amount_paise <= 0:
        raise ValueError(
            f"amount_paise must be positive for {email_id}"
        )

    txn_date = str(row["txn_date"]).strip()

    try:
        date.fromisoformat(txn_date)
    except ValueError:
        raise ValueError(
            f"txn_date must use YYYY-MM-DD format: {email_id}"
        )

    category = str(row.get("category") or "Other").strip()
    txn_type = str(row.get("txn_type") or "OTHER").strip().upper()

    confidence = float(row.get("extraction_confidence", 1.0))

    if not 0.0 <= confidence <= 1.0:
        raise ValueError(
            f"extraction_confidence must be between 0 and 1: {email_id}"
        )

    txn = Txn(
        email_id=email_id,
        direction=direction,
        amount_paise=amount_paise,
        currency=str(row.get("currency") or "INR"),
        txn_date=txn_date,
        merchant_raw=row.get("merchant_raw"),
        merchant_norm=row.get("merchant_norm"),
        reference_id=row.get("reference_id"),
        extraction_confidence=confidence,
        category=category,
        txn_type=txn_type,
        category_confidence=float(
            row.get("category_confidence", 1.0)
        ),
    )

    # Preserve explicitly supplied classifications.
    # Independent financial analytics must not silently invoke email processing categorisation.
    txn.preserve_category = True

    # Optional source metadata used by deduplication.
    txn.source_kind = row.get("source_kind")

    return txn


def normalize_transactions(rows):
    """
    Normalize a complete transaction collection.
    Reject duplicate transaction IDs before analytics.
    """

    if not isinstance(rows, (list, tuple)):
        raise TypeError("Transactions must be supplied as a list.")

    transactions = []
    seen_ids = set()

    for row in rows:
        txn = normalize_transaction(row)

        if txn.email_id in seen_ids:
            raise ValueError(
                f"Duplicate transaction ID: {txn.email_id}"
            )

        seen_ids.add(txn.email_id)
        transactions.append(txn)

    return sorted(
        transactions,
        key=lambda t: (t.txn_date, t.email_id)
    )
