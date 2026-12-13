"""E6: category z-score / IQR baseline vs Isolation Forest. Tune on VAL users only."""
import copy
import random
from bisect import bisect_left
from collections import defaultdict
from datetime import date

import numpy as np
from sklearn.ensemble import IsolationForest

from pipeline.financial_analytics.src.analytics.recurring import eligible

SEED = 42
ANOM_FLAGS = {"SPIKE", "NEW_MERCHANT", "UNUSUAL_FREQUENCY"}
Z_GRID = (2.5, 3.0, 3.5, 4.0)
IQR_GRID = (1.5, 3.0)
CONT_GRID = (0.005, 0.01, 0.02, 0.05)
MIN_IQR_HISTORY_N = 5


def _net(t):
    return t.amount_paise - getattr(t, "refunded_paise", 0)


def _event_day(t):
    """E6's shared Txn contract has date-only txn_date, not an event timestamp."""
    raw = getattr(t, "txn_date", None)
    try:
        if isinstance(raw, date):
            return raw
        return date.fromisoformat(raw)
    except (TypeError, ValueError):
        raise ValueError(
            f"E6 requires a valid ISO date in txn_date for email_id={getattr(t, 'email_id', None)!r}"
        ) from None


def features(txns):
    """Return (debit txns, X, z) using only history preceding each date group.

    X columns are log amount, category z-score, days since merchant, first-seen
    flag, and prior debit count in the trailing 30 days. The public transaction
    contract exposes date-only ``txn_date``. Records on the same date therefore
    form one simultaneous group: none can become history for another. Missing
    or invalid dates are rejected instead of being assigned an invented order.
    Category z uses expanding same-category history strictly before the group;
    no prior observations or zero historical deviation yields z=0.
    """
    deb = [t for t in txns if t.direction == "DEBIT" and eligible(t)]
    keyed = [(_event_day(t), t) for t in deb]
    keyed.sort(key=lambda pair: (pair[0], pair[1].email_id))
    deb = [t for _, t in keyed]

    by_day = defaultdict(list)
    for day, txn in keyed:
        by_day[day].append(txn)

    category_history = defaultdict(list)
    last_merchant_day = {}
    history_ordinals = []
    features_by_id = {}
    z_by_id = {}

    for day in sorted(by_day):
        ordinal = day.toordinal()
        group = by_day[day]
        count_start = bisect_left(history_ordinals, ordinal - 30)
        prior_30_count = len(history_ordinals) - count_start

        # Evaluate every same-date transaction against the same pre-date state.
        for txn in group:
            values = category_history[txn.category]
            if values:
                mean = float(np.mean(values))
                std = float(np.std(values))
                z = (_net(txn) - mean) / std if std > 0 else 0.0
            else:
                z = 0.0

            merchant = txn.merchant_norm
            previous_day = last_merchant_day.get(merchant) if merchant else None
            seen = previous_day is not None
            gap = min(ordinal - previous_day, 365) if seen else 365
            features_by_id[txn.email_id] = [
                np.log1p(_net(txn)), z, gap, int(not seen), prior_30_count
            ]
            z_by_id[txn.email_id] = z

        # Commit the entire group only after all its rows have been evaluated.
        for txn in group:
            category_history[txn.category].append(_net(txn))
            if txn.merchant_norm:
                last_merchant_day[txn.merchant_norm] = ordinal
        history_ordinals.extend([ordinal] * len(group))

    matrix = np.array([features_by_id[t.email_id] for t in deb], dtype=float).reshape(-1, 5)
    z = np.array([z_by_id[t.email_id] for t in deb], dtype=float)
    return deb, matrix, z


def _iqr_flags(deb, k):
    """Point-in-time IQR flags; each date group uses prior category history only."""
    flags = np.zeros(len(deb), dtype=bool)
    by_day = defaultdict(list)
    for index, txn in enumerate(deb):
        by_day[_event_day(txn)].append((index, txn))

    history = defaultdict(list)
    for day in sorted(by_day):
        group = by_day[day]
        for index, txn in group:
            prior = history[txn.category]
            if len(prior) >= MIN_IQR_HISTORY_N:
                q1, q3 = np.percentile(prior, [25, 75])
                flags[index] = _net(txn) > q3 + k * (q3 - q1)
        for _, txn in group:
            history[txn.category].append(_net(txn))
    return flags


def score(users_flags, per_user_deb):
    tp = fp = fn = tn = 0
    by_flag = defaultdict(lambda: [0, 0])          # flag -> [caught, total]
    for flags, deb in zip(users_flags, per_user_deb):
        for f, t in zip(flags, deb):
            tf = getattr(t, "truth_flag", None)
            truth = tf in ANOM_FLAGS
            tp += f and truth
            fp += f and not truth
            fn += (not f) and truth
            tn += (not f) and not truth
            if truth:
                by_flag[tf][0] += int(f)
                by_flag[tf][1] += 1
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {"precision": p, "recall": r, "f1": f1,
            "false_positive_rate": fp / (fp + tn) if fp + tn else 0.0,
            "tp": int(tp), "fp": int(fp), "fn": int(fn), "n_truth": int(tp + fn),
            "unreliable": bool(tp + fn < 10),
            "recall_per_type": {k: {"recall": c / n, "support": n, "unreliable": n < 10}
                                for k, (c, n) in sorted(by_flag.items())}}


def _baseline(feats, kind, thr):
    return [(_iqr_flags(d, thr) if kind == "iqr" else z > thr) for d, _, z in feats]


def _iforest(model, feats):
    return [model.predict(X) == -1 if len(X) else np.zeros(0, bool) for _, X, _ in feats]


def run_e6(train_users, val_users, test_users):
    tr, va, te = ([features(u) for u in g] for g in (train_users, val_users, test_users))
    deb = lambda fs: [d for d, _, _ in fs]

    best = None                                       # baseline: tune on VAL
    for kind, grid in (("zscore", Z_GRID), ("iqr", IQR_GRID)):
        for thr in grid:
            f1 = score(_baseline(va, kind, thr), deb(va))["f1"]
            if best is None or (f1, thr) > best[0]:
                best = ((f1, thr), kind, thr)
    _, bkind, bthr = best

    Xtr = np.vstack([X for _, X, _ in tr])            # IF: fit on TRAIN, contamination on VAL
    bi = None
    for c in CONT_GRID:
        m = IsolationForest(n_estimators=200, contamination=c, random_state=SEED).fit(Xtr)
        f1 = score(_iforest(m, va), deb(va))["f1"]
        if bi is None or (f1, -c) > bi[0]:
            bi = ((f1, -c), c, m)
    _, cont, model = bi

    base_t = score(_baseline(te, bkind, bthr), deb(te))   # TEST touched once
    if_t = score(_iforest(model, te), deb(te))
    return {"baseline": {"method": bkind, "threshold": bthr, **base_t},
            "isolation_forest": {"contamination": cont, **if_t},
            "iforest_beats_baseline": bool(if_t["f1"] > base_t["f1"]),
            "tuned_on": "validation users only",
            "n_users": {"train": len(train_users), "val": len(val_users),
                        "test": len(test_users)}}


def make_users(base, n=24, seed=SEED):
    """INTERIM users from one fixture until email processing's generator lands:
    jitter amounts +-15%, inject 3 spikes x4..x10. Labels truth_flag=SPIKE."""
    rng, users = random.Random(seed), []
    for _ in range(n):
        u = [copy.copy(t) for t in base]
        for t in u:
            if t.txn_type == "PURCHASE" and t.direction == "DEBIT":
                t.amount_paise = max(100, int(t.amount_paise * rng.uniform(0.85, 1.15)))
        pool = [t for t in u if t.txn_type == "PURCHASE" and t.direction == "DEBIT"
                and not getattr(t, "truth_flag", None)]
        for t in rng.sample(pool, 3):
            t.amount_paise = int(t.amount_paise * rng.uniform(4, 10))
            t.truth_flag = "SPIKE"
        users.append(u)
    return users


def split_users(users, seed=SEED):
    idx = list(range(len(users)))
    random.Random(seed).shuffle(idx)
    a, b = int(len(idx) * 0.5), int(len(idx) * 0.75)
    pick = lambda ix: [users[i] for i in ix]
    return pick(idx[:a]), pick(idx[a:b]), pick(idx[b:])
