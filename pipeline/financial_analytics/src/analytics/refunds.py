from datetime import date
from difflib import SequenceMatcher

WINDOW_DAYS = 60
THRESHOLD = 0.8
PURCHASE_TYPES = {"PURCHASE", "SUBSCRIPTION", "BILL"}


def _sim(a, b):
    return SequenceMatcher(None, a or "", b or "").ratio()


def link_refunds(txns, window_days=WINDOW_DAYS, threshold=THRESHOLD):
    for t in txns:
        t.refund_of = None
        t.refunded_paise = 0

    primary = [t for t in txns if getattr(t, "is_primary", 1)]
    purchases = [t for t in primary
                 if t.direction == "DEBIT" and t.txn_type in PURCHASE_TYPES]
    refunds = sorted(
        (t for t in primary if t.direction == "CREDIT" and t.txn_type == "REFUND"),
        key=lambda t: t.txn_date,
    )

    for r in refunds:
        rd = date.fromisoformat(r.txn_date)
        best = None
        for p in purchases:
            gap = (rd - date.fromisoformat(p.txn_date)).days
            if gap < 0 or gap > window_days:
                continue
            if _sim(p.merchant_norm, r.merchant_norm) < threshold:
                continue
            remaining = p.amount_paise - p.refunded_paise
            if r.amount_paise > remaining:
                continue
            key = (r.amount_paise != remaining, gap)  # exact amount first, then nearest
            if best is None or key < best[0]:
                best = (key, p)
        if best:
            p = best[1]
            r.refund_of = p.email_id
            p.refunded_paise += r.amount_paise
            r.category = p.category  # offsets purchase category
    return txns