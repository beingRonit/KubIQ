
from calendar import monthrange
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from .types import Series


# period: (nominal_days, tolerance_days, min_occurrences)
PERIODS = {
    "WEEKLY": (7, 2, 4),
    "MONTHLY": (30, 5, 3),
    "QUARTERLY": (91, 10, 3),
    "ANNUAL": (365, 20, 2),
}

AMT_TOL = 0.15
MIN_AMT_FIT = 0.7

FORCE_TYPES = {"SUBSCRIPTION", "BILL", "SALARY"}
RECURRING_TYPES = FORCE_TYPES | {"PURCHASE"}

MIN_GAP_DAYS = 3
CANCEL_GRACE = 0.5


def _d(t):
    return date.fromisoformat(t.txn_date)


def eligible(t):
    """Primary, counted, non-refund, not fully refunded."""
    if not getattr(t, "counts_in_totals", 1):
        return False

    if t.txn_type == "REFUND":
        return False

    if getattr(t, "refunded_paise", 0) >= t.amount_paise:
        return False

    return True


def _add_months(d, n):
    m = d.month - 1 + n
    y = d.year + m // 12
    m = m % 12 + 1

    return date(
        y,
        m,
        min(d.day, monthrange(y, m)[1])
    )


def _next_expected(last, period, nominal):
    if period == "MONTHLY":
        return _add_months(last, 1)

    if period == "QUARTERLY":
        return _add_months(last, 3)

    if period == "ANNUAL":
        return _add_months(last, 12)

    return last + timedelta(days=nominal)


def _amount_fit(txns):
    """Calculate the proportion of amounts within 15% of the median."""
    if not txns:
        return 0

    amounts = [t.amount_paise for t in txns]
    med = median(amounts)

    if med <= 0:
        return 0

    return sum(
        abs(amount - med) <= AMT_TOL * med
        for amount in amounts
    ) / len(amounts)


def _best_cadence_members(txns, nominal, tolerance):
    """
    Select the longest sequence of transactions whose consecutive
    dates match the expected recurring interval.

    For equal-length sequences, prefer stronger amount consistency.
    """
    if not txns:
        return []

    best_ending = []

    for i, txn in enumerate(txns):
        best_path = [i]

        for j in range(i):
            gap = (_d(txn) - _d(txns[j])).days

            if gap <= MIN_GAP_DAYS:
                continue

            if abs(gap - nominal) > tolerance:
                continue

            candidate = best_ending[j] + [i]

            candidate_txns = [
                txns[k] for k in candidate
            ]

            current_txns = [
                txns[k] for k in best_path
            ]

            candidate_score = (
                len(candidate),
                _amount_fit(candidate_txns),
            )

            current_score = (
                len(best_path),
                _amount_fit(current_txns),
            )

            if candidate_score > current_score:
                best_path = candidate

        best_ending.append(best_path)

    best_path = max(
        best_ending,
        key=lambda path: (
            len(path),
            _amount_fit([txns[k] for k in path]),
        ),
    )

    return [txns[k] for k in best_path]


def detect_recurring(txns, as_of=None):
    if not txns:
        return []

    as_of = (
        date.fromisoformat(as_of)
        if as_of
        else max(_d(t) for t in txns)
    )

    groups = defaultdict(list)

    for t in txns:
        if (
            t.merchant_norm
            and t.txn_type in RECURRING_TYPES
            and eligible(t)
        ):
            groups[
                (t.merchant_norm, t.direction)
            ].append(t)

    out = []

    for (merchant, _), group in groups.items():
        group.sort(
            key=lambda t: (t.txn_date, t.email_id)
        )

        if len(group) < 2:
            continue

        candidates = []

        for period, (
            nominal,
            tolerance,
            min_n
        ) in PERIODS.items():

            members = _best_cadence_members(
                group,
                nominal,
                tolerance,
            )

            if len(members) < min_n:
                continue

            candidates.append({
                "period": period,
                "nominal": nominal,
                "members": members,
                "amount_fit": _amount_fit(members),
                "dates": [_d(t) for t in members],
            })

        if not candidates:
            continue

        # Prefer the cadence that explains the most transactions, then the
        # strongest amount consistency. The amount-stability gate is applied
        # only after this selection so that a sparse, coarser subset of a
        # frequent variable-amount merchant cannot evade it and be reported as
        # recurring (for example, quarterly picks from monthly groceries).
        best = max(
            candidates,
            key=lambda c: (
                len(c["members"]),
                c["amount_fit"],
            ),
        )

        members = best["members"]
        forced = any(
            t.txn_type in FORCE_TYPES
            for t in members
        )

        if not forced and best["amount_fit"] < MIN_AMT_FIT:
            continue

        dates = best["dates"]
        period = best["period"]
        nominal = best["nominal"]

        nxt = _next_expected(
            dates[-1],
            period,
            nominal,
        )

        cancelled = (
            as_of
            > nxt + timedelta(days=CANCEL_GRACE * nominal)
        )

        out.append(
            Series(
                merchant_norm=merchant,
                period=period,
                typical_amount_paise=int(
                    median([
                        t.amount_paise
                        for t in members[-3:]
                    ])
                ),
                txn_email_ids=[
                    t.email_id for t in members
                ],
                next_expected=nxt.isoformat(),
                status=(
                    "POSSIBLY_CANCELLED"
                    if cancelled
                    else "ACTIVE"
                ),
            )
        )

    return out
