from itertools import combinations

from pipeline.financial_analytics.src.analytics.dedup import dedup


def _pairs(groups):
    out = set()
    for ids in groups.values():
        out |= {frozenset(p) for p in combinations(ids, 2)}
    return out


def evaluate(users, threshold):
    """users: list of Txn lists (one per user). Truth attrs: truth_dup_group, truth_flag."""
    tp = fp = fn = 0
    hn_total = hn_merged = 0
    for txns in users:
        dedup(txns, threshold)
        truth, pred, hn = {}, {}, {}
        for t in txns:
            if t.truth_dup_group:
                truth.setdefault(t.truth_dup_group, []).append(t.email_id)
            pred.setdefault(t.dedup_group, []).append(t.email_id)
            if t.truth_flag == "HARD_NEG":
                key = (t.txn_date, t.amount_paise, t.merchant_norm, t.direction)
                hn.setdefault(key, []).append(t)
        tp_s, pr_s = _pairs(truth), _pairs(pred)
        tp += len(tp_s & pr_s)
        fp += len(pr_s - tp_s)
        fn += len(tp_s - pr_s)
        for ts in hn.values():
            for a, b in combinations(ts, 2):
                hn_total += 1
                hn_merged += int(a.dedup_group == b.dedup_group)
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f1 = 2 * p * r / (p + r) if p + r else 0.0
    return {
        "threshold": threshold, "pair_precision": p, "pair_recall": r, "pair_f1": f1,
        "hard_neg_pairs": hn_total, "hard_neg_merge_rate":
            (hn_merged / hn_total if hn_total else None),
        "true_pairs": tp + fn,
    }


def tune_threshold(val_users, grid=(0.6, 0.7, 0.8, 0.9)):
    """VALIDATION users only. Require zero hard-neg merges, then best F1, tie -> higher thr."""
    best = None
    for thr in grid:
        m = evaluate(val_users, thr)
        if (m["hard_neg_merge_rate"] or 0) > 0:
            continue
        key = (m["pair_f1"], thr)
        if best is None or key > best[0]:
            best = (key, thr)
    return best[1] if best else max(grid)