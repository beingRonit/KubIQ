"""E7 bill-increase detection: latest bill vs median of previous 3 bills.
Truth: txn.truth_flag == "BILL_INCREASE" (generator: gt_anomalies bill_increase).
Population = bills with >= MIN_PRIOR earlier bills. Injected increases outside that
population count as false negatives (honest recall)."""
from pipeline.financial_analytics.src.analytics.bills import MIN_PRIOR, WINDOW, detect_bill_increase, judged_bills
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.refunds import link_refunds

GRID = (0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50)
TRUTH = "BILL_INCREASE"


def evaluate(users, pct, threshold=0.8, require_jump=True):
    tp = fp = fn = tn = 0
    n_injected = 0
    for txns in users:
        txns = link_refunds(dedup(txns, threshold))
        flagged = {a.email_id for a in detect_bill_increase(txns, pct, require_jump)[0]}
        judged = {b.email_id for b in judged_bills(txns)}
        truth = {t.email_id for t in txns if getattr(t, "truth_flag", None) == TRUTH}
        n_injected += len(truth)
        tp += len(flagged & truth)
        fp += len(flagged - truth)
        fn += len(truth - flagged)
        tn += len(judged - flagged - truth)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"pct": pct, "window": WINDOW, "min_prior": MIN_PRIOR,
            "require_jump": require_jump, "precision": p, "recall": r, "f1": f,
            "false_positive_rate": fp / (fp + tn) if fp + tn else None,
            "tp": tp, "fp": fp, "fn": fn, "n_injected": n_injected,
            "unreliable": n_injected < 10}


def tune_pct(val_users, grid=GRID, **kw):
    """VALIDATION users only. Best F1; ties -> middle of the tied range
    (extreme ends of a plateau are fragile)."""
    scores = [(evaluate(val_users, pct, **kw)["f1"], pct) for pct in grid]
    top = max(f for f, _ in scores)
    tied = [pct for f, pct in scores if abs(f - top) < 1e-9]
    return tied[len(tied) // 2]
