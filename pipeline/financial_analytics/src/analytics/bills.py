from collections import defaultdict
from statistics import median

from .recurring import eligible
from .types import Anomaly

DEFAULT_PCT = 0.25      # tune on VALIDATION users (src/eval/e7.tune_pct)
WINDOW = 3              # trailing bills used for the baseline median
MIN_PRIOR = 3           # need this many earlier bills to judge one


def bill_groups(txns):
    """{merchant_norm: [bill txns sorted by date]} over counted DEBIT BILL txns."""
    g = defaultdict(list)
    for t in txns:
        if (t.txn_type == "BILL" and t.direction == "DEBIT"
                and t.merchant_norm and eligible(t)):
            g[t.merchant_norm].append(t)
    for v in g.values():
        v.sort(key=lambda t: (t.txn_date, t.email_id))
    return g


def judged_bills(txns):
    """Bills that have enough history to be judged (the evaluation population)."""
    return [b for g in bill_groups(txns).values() for b in g[MIN_PRIOR:]]


def detect_bill_increase(txns, pct=DEFAULT_PCT, require_jump=True):
    """Latest bill vs median of previous WINDOW bills of the same merchant.
    require_jump also needs +pct over the immediately previous bill, so one
    step change is flagged once, not on every following bill.
    Returns Anomaly(kind=BILL_INCREASE, score=ratio-1). Also returns evidence ids
    via the second tuple item: {email_id: [prior bill ids]}."""
    out, evidence = [], {}
    for bills in bill_groups(txns).values():
        # txn_date has day precision only. Bills on one date are simultaneous,
        # so none may become another same-day bill's trailing baseline.
        by_day = defaultdict(list)
        for bill in bills:
            by_day[bill.txn_date].append(bill)

        history = []
        for day in sorted(by_day):
            current = sorted(by_day[day], key=lambda bill: bill.email_id)
            if len(history) >= MIN_PRIOR:
                prior = history[-WINDOW:]
                base = median(bill.amount_paise for bill in prior)
                previous_day = history[-1].txn_date
                previous_day_amounts = {
                    bill.amount_paise for bill in history
                    if bill.txn_date == previous_day
                }
                # If several distinct bills share the latest prior date, the
                # date-only contract cannot identify an immediate predecessor.
                previous_amount = (next(iter(previous_day_amounts))
                                   if len(previous_day_amounts) == 1 else None)
                for bill in current:
                    amount = bill.amount_paise
                    if base <= 0 or amount <= base * (1 + pct):
                        continue
                    if require_jump and (previous_amount is None
                                         or amount <= previous_amount * (1 + pct)):
                        continue
                    out.append(Anomaly(bill.email_id, "BILL_INCREASE", amount / base - 1))
                    evidence[bill.email_id] = [item.email_id for item in prior]
            history.extend(current)
    return out, evidence
