from collections import defaultdict
from datetime import date
from statistics import median

from .bills import DEFAULT_PCT, detect_bill_increase
from .recurring import PERIODS, detect_recurring, eligible
from .types import Anomaly

Z_THRESH = 3.5          # modified z (MAD)
MIN_CAT_N = 5
SPIKE_MIN_MULT = 3.0    # also >= 3x category median
NEW_MIN_HISTORY_DAYS = 60
NEW_MIN_MULT = 3.0      # vs median debit
DOUBLE_FRAC = 0.5       # gap < 0.5 * period -> double charge


def _d(t):
    raw = getattr(t, "txn_date", None)
    try:
        if isinstance(raw, date):
            return raw
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise ValueError(
            f"Anomaly detection requires a valid ISO date in txn_date for email_id={getattr(t, 'email_id', None)!r}"
        ) from None


def _net(t):
    return t.amount_paise - getattr(t, "refunded_paise", 0)


def detect_anomalies(txns, series=None, bill_pct=DEFAULT_PCT):
    """Return at most one anomaly per transaction using prior-date history.

    Priority remains BILL_INCREASE > UNUSUAL_FREQUENCY > AMOUNT_SPIKE >
    NEW_MERCHANT. The ``series`` argument remains for call compatibility, but
    full-window series are not used to label earlier events. Recurrence evidence
    is rebuilt from transactions strictly before each date group. The shared
    Txn contract exposes date-only ``txn_date``; same-date transactions are
    simultaneous and update history only after the whole group is evaluated.
    """
    txns = list(txns)
    day_by_id = {t.email_id: _d(t) for t in txns}
    by_id = {t.email_id: t for t in txns}
    found = {}

    def put(txn, kind, score):
        found.setdefault(txn.email_id, Anomaly(txn.email_id, kind, float(score)))

    # E7's established bill logic uses preceding bills; preserve it and priority.
    for anomaly in detect_bill_increase(txns, bill_pct)[0]:
        put(by_id[anomaly.email_id], "BILL_INCREASE", anomaly.score)

    by_day = defaultdict(list)
    for txn in txns:
        by_day[day_by_id[txn.email_id]].append(txn)

    history = []
    prior_category_amounts = defaultdict(list)
    prior_debits = []
    seen_merchants = set()

    for day in sorted(by_day):
        group = sorted(by_day[day], key=lambda txn: txn.email_id)
        prior_series = detect_recurring(history, as_of=day.isoformat()) if history else []
        history_by_id = {txn.email_id: txn for txn in history}

        # A historical cadence must already be established before this date.
        # All candidates on the current date compare against the same history.
        prior_series_by_key = {}
        for recurring in prior_series:
            members = [history_by_id[eid] for eid in recurring.txn_email_ids
                       if eid in history_by_id]
            for member in members:
                prior_series_by_key[(member.merchant_norm, member.direction)] = (
                    recurring, members
                )
        for txn in group:
            match = prior_series_by_key.get((txn.merchant_norm, txn.direction))
            if match and eligible(txn):
                recurring, members = match
                prior_member_days = [
                    _d(member) for member in members
                    if member.merchant_norm == txn.merchant_norm
                    and member.direction == txn.direction
                ]
                if prior_member_days:
                    gap = (day - max(prior_member_days)).days
                    nominal = PERIODS[recurring.period][0]
                    if 0 <= gap < DOUBLE_FRAC * nominal:
                        prior_merchant = [
                            item for item in history
                            if item.merchant_norm == txn.merchant_norm
                            and item.direction == txn.direction
                            and eligible(item)
                        ]
                        # An early repeat is only a double charge when the
                        # established cadence accounts for the merchant's prior
                        # activity. If the merchant already transacted outside
                        # that series (for example twice-monthly groceries), it
                        # has no single cadence to double up.
                        if len(prior_merchant) <= len(members):
                            put(txn, "UNUSUAL_FREQUENCY", nominal / max(gap, 1))

        current_debits = [txn for txn in group
                          if txn.direction == "DEBIT" and eligible(txn)]

        # Amount spikes use the user's prior same-category purchases only.
        for txn in current_debits:
            prior = prior_category_amounts[txn.category]
            if len(prior) < MIN_CAT_N:
                continue
            values = [_net(item) for item in prior]
            baseline = median(values)
            mad = median(abs(value - baseline) for value in values)
            value = _net(txn)
            if baseline > 0 and mad > 0:
                z = 0.6745 * (value - baseline) / mad
                if z > Z_THRESH and value >= SPIKE_MIN_MULT * baseline:
                    put(txn, "AMOUNT_SPIKE", z)

        # New-merchant baseline and novelty use only debit history before T.
        if prior_debits:
            first_prior_day = min(_d(item) for item in prior_debits)
            baseline = median(_net(item) for item in prior_debits)
            if (day - first_prior_day).days >= NEW_MIN_HISTORY_DAYS and baseline > 0:
                for txn in current_debits:
                    merchant = txn.merchant_norm
                    if (merchant and merchant not in seen_merchants
                            and _net(txn) >= NEW_MIN_MULT * baseline):
                        put(txn, "NEW_MERCHANT", _net(txn) / baseline)

        # Commit the complete date group after scoring it, preventing same-day
        # records from becoming one another's history.
        history.extend(group)
        for txn in current_debits:
            prior_category_amounts[txn.category].append(txn)
            prior_debits.append(txn)
            if txn.merchant_norm:
                seen_merchants.add(txn.merchant_norm)

    return sorted(found.values(), key=lambda anomaly: (
        day_by_id[anomaly.email_id], anomaly.email_id
    ))
