
"""Deterministic insights (no LLM). Every insight carries evidence_transaction_ids;
no evidence -> no insight. Every number in the text is derived from the evidence txns.
"""
from collections import defaultdict
from datetime import date
from statistics import median

from .bills import MIN_PRIOR, WINDOW, bill_groups
from .recurring import eligible
from .types import Insight

ANNUAL_COUNT = {"WEEKLY": 52, "MONTHLY": 12, "QUARTERLY": 4, "ANNUAL": 1}
FORGOTTEN_MIN_CHARGES = 6
SHIFT_MIN_PCT = 0.30
SHIFT_MIN_PAISE = 100_000
SPEND_PEERS = 6
SKIP_CATEGORIES = {"Other", "Transfer"}

KIND_ORDER = [
    "BILL_INCREASE",
    "POSSIBLY_CANCELLED",
    "UNUSUAL_SPEND",
    "TOP_CATEGORY_SHIFT",
    "FORGOTTEN_SUBSCRIPTION",
]


def inr(paise):
    sign, paise = ("-" if paise < 0 else ""), abs(int(paise))
    r, p = divmod(paise, 100)
    s = str(r)

    if len(s) > 3:
        head, tail = s[:-3], s[-3:]
        parts = []

        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]

        s = ",".join(([head] if head else []) + parts + [tail])

    return f"{sign}\u20b9{s}" + (f".{p:02d}" if p else "")


def _title(t):
    return (t.merchant_norm or t.merchant_raw or "Unknown").title()


def _net(t):
    return t.amount_paise - getattr(t, "refunded_paise", 0)


def _prev_month(ym):
    y, m = int(ym[:4]), int(ym[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _desc(ts):
    return sorted(
        ts,
        key=lambda t: (t.txn_date, t.email_id),
        reverse=True
    )


def generate_insights(txns, series, anomalies):
    by_id = {t.email_id: t for t in txns}

    debits = [
        t for t in txns
        if t.direction == "DEBIT" and eligible(t)
    ]

    found = []

    def add(kind, when, text, ids):
        found.append(
            (kind, when, Insight(kind, text, list(ids)))
        )

    # --------------------------------------------------------
    # BILL_INCREASE
    # --------------------------------------------------------
    groups = bill_groups(txns)

    for a in anomalies:
        if a.kind != "BILL_INCREASE" or a.email_id not in by_id:
            continue

        t = by_id[a.email_id]
        g = groups.get(t.merchant_norm, [])
        ids = [b.email_id for b in g]

        if t.email_id not in ids:
            continue

        i = ids.index(t.email_id)
        prior = g[max(0, i - WINDOW):i]

        if len(prior) < MIN_PRIOR:
            continue

        base = median(b.amount_paise for b in prior)

        pct = round((t.amount_paise / base - 1) * 100)

        add(
            "BILL_INCREASE",
            t.txn_date,
            f"{_title(t)} bill for {t.txn_date[:7]} is {pct}% higher than the median "
            f"of the previous {len(prior)} bills.",
            [t.email_id] + [b.email_id for b in reversed(prior)]
        )

    # --------------------------------------------------------
    # UNUSUAL_SPEND
    # AMOUNT_SPIKE / NEW_MERCHANT / UNUSUAL_FREQUENCY
    # --------------------------------------------------------
    for a in anomalies:
        t = by_id.get(a.email_id)

        if t is None or a.kind == "BILL_INCREASE":
            continue

        if a.kind == "AMOUNT_SPIKE":
            peers = _desc([
                x for x in debits
                if x.category == t.category
                and x.email_id != t.email_id
            ])

            peers = peers[:SPEND_PEERS]

            if not peers:
                continue

            med = median(_net(x) for x in peers)

            if med <= 0:
                continue

            add(
                "UNUSUAL_SPEND",
                t.txn_date,
                f"{_title(t)} charged {inr(_net(t))} on {t.txn_date}, about "
                f"{_net(t) / med:.0f}x the median of {len(peers)} other {t.category} "
                f"transactions ({inr(med)}).",
                [t.email_id] + [x.email_id for x in peers]
            )

        elif a.kind == "NEW_MERCHANT":
            add(
                "UNUSUAL_SPEND",
                t.txn_date,
                f"First charge from {_title(t)}: {inr(_net(t))} on {t.txn_date}.",
                [t.email_id]
            )

        elif a.kind == "UNUSUAL_FREQUENCY":
            # The extra charge is intentionally excluded from the recurring
            # series. Find the established series using the merchant instead.
            candidates = [
                s for s in series
                if s.merchant_norm == t.merchant_norm
                and s.period in ANNUAL_COUNT
            ]

            if not candidates:
                continue

            # Find the latest prior transaction in each matching series.
            candidates_with_prior = []

            for s in candidates:
                prior_rows = [
                    by_id[i]
                    for i in s.txn_email_ids
                    if i in by_id
                    and date.fromisoformat(by_id[i].txn_date)
                    < date.fromisoformat(t.txn_date)
                ]

                if prior_rows:
                    prev_row = max(
                        prior_rows,
                        key=lambda x: (x.txn_date, x.email_id)
                    )

                    candidates_with_prior.append((prev_row, s))

            if not candidates_with_prior:
                continue

            # Select the matching series with the most recent prior charge.
            prev, s = max(
                candidates_with_prior,
                key=lambda item: (
                    item[0].txn_date,
                    item[0].email_id
                )
            )

            gap = (
                date.fromisoformat(t.txn_date)
                - date.fromisoformat(prev.txn_date)
            ).days

            add(
                "UNUSUAL_SPEND",
                t.txn_date,
                f"{_title(t)} charged twice {gap} days apart ({inr(prev.amount_paise)} on "
                f"{prev.txn_date}, {inr(t.amount_paise)} on {t.txn_date}); usual cadence "
                f"is {s.period.lower()}.",
                [t.email_id, prev.email_id]
            )

    # --------------------------------------------------------
    # POSSIBLY_CANCELLED / FORGOTTEN_SUBSCRIPTION
    # --------------------------------------------------------
    for s in series:
        ids = [
            i for i in s.txn_email_ids
            if i in by_id
        ]

        if not ids:
            continue

        rows = _desc([by_id[i] for i in ids])
        name = _title(rows[0])

        if s.status == "POSSIBLY_CANCELLED":
            add(
                "POSSIBLY_CANCELLED",
                rows[0].txn_date,
                f"No {name} charge since {rows[0].txn_date}; the next one was expected "
                f"around {s.next_expected}.",
                [r.email_id for r in rows[:3]]
            )

        elif (
            all(
                r.txn_type == "SUBSCRIPTION"
                and r.direction == "DEBIT"
                for r in rows
            )
            and len(rows) >= FORGOTTEN_MIN_CHARGES
        ):
            yearly = s.typical_amount_paise * ANNUAL_COUNT[s.period]

            add(
                "FORGOTTEN_SUBSCRIPTION",
                rows[0].txn_date,
                f"{name} recurs {s.period.lower()} at {inr(s.typical_amount_paise)} "
                f"({len(rows)} charges so far, about {inr(yearly)} a year). "
                f"Review whether you still use it.",
                [r.email_id for r in rows]
            )

    # --------------------------------------------------------
    # TOP_CATEGORY_SHIFT
    # Latest month vs previous calendar month
    # --------------------------------------------------------
    cat_month = defaultdict(lambda: defaultdict(list))

    for t in debits:
        if t.category not in SKIP_CATEGORIES:
            cat_month[t.category][t.txn_date[:7]].append(t)

    months = sorted({
        m
        for c in cat_month.values()
        for m in c
    })

    if months:
        cur_m = months[-1]
        prev_m = _prev_month(cur_m)

        best = None

        for cat, mm in cat_month.items():
            cur = sum(
                _net(t) for t in mm.get(cur_m, [])
            )

            prev = sum(
                _net(t) for t in mm.get(prev_m, [])
            )

            if prev <= 0 or cur <= 0:
                continue

            delta = cur - prev

            if (
                abs(delta) / prev >= SHIFT_MIN_PCT
                and abs(delta) >= SHIFT_MIN_PAISE
            ):
                if best is None or abs(delta) > abs(best[1]):
                    best = (cat, delta, cur, prev)

        if best:
            cat, delta, cur, prev = best

            pct = round(abs(delta) / prev * 100)

            ev = _desc(
                cat_month[cat][cur_m]
                + cat_month[cat][prev_m]
            )

            add(
                "TOP_CATEGORY_SHIFT",
                cur_m + "-31",
                f"{cat} spending in {cur_m} is {pct}% "
                f"{'higher' if delta > 0 else 'lower'} "
                f"than in {prev_m} ({inr(cur)} vs {inr(prev)}).",
                [t.email_id for t in ev]
            )

    # --------------------------------------------------------
    # FINAL ORDER AND EVIDENCE VALIDATION
    # --------------------------------------------------------
    found.sort(
        key=lambda x: x[1],
        reverse=True
    )

    found.sort(
        key=lambda x: KIND_ORDER.index(x[0])
    )

    return [
        ins
        for _, _, ins in found
        if ins.evidence_transaction_ids
        and all(
            i in by_id
            for i in ins.evidence_transaction_ids
        )
    ]
