
from datetime import date
from difflib import SequenceMatcher

DEFAULT_THRESHOLD = 0.8
EXCLUDED_TYPES = {"P2P_TRANSFER", "SELF_TRANSFER"}
SOURCE_RANK = {"bank": 0, "upi": 1, "merchant": 2}


def _sim(a, b):
    return SequenceMatcher(None, a or "", b or "").ratio()


def _days(a, b):
    return abs(
        (date.fromisoformat(b.txn_date) -
         date.fromisoformat(a.txn_date)).days
    )


def _find(p, i):
    while p[i] != i:
        p[i] = p[p[i]]
        i = p[i]
    return i


def _reference_match(a, b):
    """
    Shared reference IDs are only considered duplicates when
    the transactions are compatible.
    """
    if a.direction != b.direction:
        return False

    if a.amount_paise != b.amount_paise:
        return False

    merchant_a = (a.merchant_norm or "").strip()
    merchant_b = (b.merchant_norm or "").strip()

    if merchant_a and merchant_b:
        if _sim(merchant_a, merchant_b) < 0.5:
            return False

    return True


def _fallback_match(a, b, thr):
    if a.direction != b.direction:
        return False

    if a.amount_paise != b.amount_paise:
        return False

    # Conflicting reference IDs indicate separate payments.
    if (
        a.reference_id
        and b.reference_id
        and a.reference_id != b.reference_id
    ):
        return False

    # Identical sender text is a hard negative.
    if (a.merchant_raw or "") == (b.merchant_raw or ""):
        return False

    return _sim(a.merchant_norm, b.merchant_norm) >= thr


def _rank(t):
    # Preference: bank > UPI app > merchant.
    src = SOURCE_RANK.get(
        getattr(t, "source_kind", None), 3
    )

    return (
        src,
        0 if t.reference_id else 1,
        -t.extraction_confidence,
        t.email_id
    )


def dedup(txns, threshold=DEFAULT_THRESHOLD):
    n = len(txns)
    parent = list(range(n))

    def union(a, b):
        ra = _find(parent, a)
        rb = _find(parent, b)

        if ra != rb:
            parent[rb] = ra

    # Rule 1: shared reference ID with compatibility checks.
    by_ref = {}

    for i, t in enumerate(txns):
        if not t.reference_id:
            continue

        key = t.reference_id

        for j in by_ref.get(key, []):
            if _reference_match(txns[j], t):
                union(j, i)

        by_ref.setdefault(key, []).append(i)

    # Rule 2: same direction + amount, within one day,
    # with sufficiently similar merchant names.
    order = sorted(
        range(n),
        key=lambda i: txns[i].txn_date
    )

    for pos, i in enumerate(order):
        for j in order[pos + 1:]:
            if _days(txns[i], txns[j]) > 1:
                break

            if _fallback_match(
                txns[i], txns[j], threshold
            ):
                union(i, j)

    # Build duplicate groups.
    groups = {}

    for i in range(n):
        groups.setdefault(
            _find(parent, i), []
        ).append(i)

    # Select primary transaction and update totals flags.
    for gid, idxs in enumerate(groups.values(), 1):
        primary = min(
            idxs,
            key=lambda i: _rank(txns[i])
        )

        for i in idxs:
            t = txns[i]

            t.dedup_group = gid
            t.is_primary = int(i == primary)

            t.counts_in_totals = int(
                i == primary
                and t.category != "Transfer"
                and t.txn_type not in EXCLUDED_TYPES
            )

    return txns
