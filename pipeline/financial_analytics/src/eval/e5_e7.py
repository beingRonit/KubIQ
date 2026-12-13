"""E5 recurring, E6 anomalies (spike / new merchant / unusual frequency).
E7 bill-increase lives in src/eval/e7.py. evaluate()["robustness"] = extra check: no flags on negatives.

users: list of Txn lists (one per user). Truth attrs on each Txn:
  truth_series : period string (WEEKLY|MONTHLY|QUARTERLY|ANNUAL) or None
  truth_flag   : SPIKE | BILL_INCREASE | HARD_NEG | REFUND | REFUND_ORIGIN | None
"""
from collections import defaultdict

from pipeline.financial_analytics.src.analytics.anomaly import detect_anomalies
from pipeline.financial_analytics.src.analytics.dedup import EXCLUDED_TYPES, dedup
from pipeline.financial_analytics.src.analytics.recurring import detect_recurring
from pipeline.financial_analytics.src.analytics.refunds import link_refunds

FLAG_TO_KIND = {"SPIKE": "AMOUNT_SPIKE"}   # BILL_INCREASE is scored in E7
NEGATIVE_FLAGS = {"HARD_NEG", "REFUND", "REFUND_ORIGIN"}
MIN_SUPPORT = 10    # same convention as metrics_writer.per_class_report


def _prf(tp, fp, fn):
    p = tp / (tp + fp) if tp + fp else 0.0
    r = tp / (tp + fn) if tp + fn else 0.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return p, r, f


def run_pipeline(txns, threshold=0.8):
    txns = link_refunds(dedup(txns, threshold))
    series = detect_recurring(txns)
    return txns, series, detect_anomalies(txns, series)


def evaluate(users, threshold=0.8):
    """Run pipeline once per user; return {"E5":..., "E6":..., "robustness":...}."""
    s_tp = s_fp = s_fn = period_ok = 0
    k = defaultdict(lambda: [0, 0, 0])          # kind -> tp, fp, fn
    neg_flags = neg_series = 0
    n_txns = 0

    for txns in users:
        txns, series, anoms = run_pipeline(txns, threshold)
        by_id = {t.email_id: t for t in txns}
        n_txns += len(txns)

        # E5
        truth = {t.merchant_norm: t.truth_series for t in txns
                 if getattr(t, "truth_series", None)}
        pred = {s.merchant_norm: s.period for s in series}
        s_tp += len(truth.keys() & pred.keys())
        s_fp += len(pred.keys() - truth.keys())
        s_fn += len(truth.keys() - pred.keys())
        period_ok += sum(truth[m] == pred[m] for m in truth.keys() & pred.keys())

        # E6
        t_set = {t.email_id: FLAG_TO_KIND[t.truth_flag] for t in txns
                 if getattr(t, "truth_flag", None) in FLAG_TO_KIND}
        p_set = {a.email_id: a.kind for a in anoms if a.kind != "BILL_INCREASE"}
        for eid in t_set.keys() | p_set.keys():
            tk, pk = t_set.get(eid), p_set.get(eid)
            if tk and tk == pk:
                k[tk][0] += 1
            else:
                if pk:
                    k[pk][1] += 1
                if tk:
                    k[tk][2] += 1

        # robustness: negatives must never be flagged or pulled into a series
        def is_neg(t):
            return (getattr(t, "truth_flag", None) in NEGATIVE_FLAGS
                    or t.txn_type in EXCLUDED_TYPES or t.txn_type == "REFUND")
        neg_flags += sum(is_neg(by_id[a.email_id]) for a in anoms)
        neg_series += sum(is_neg(by_id[i]) for s in series for i in s.txn_email_ids)

    p, r, f = _prf(s_tp, s_fp, s_fn)
    e5 = {"series_precision": p, "series_recall": r, "series_f1": f,
          "period_accuracy": period_ok / s_tp if s_tp else None,
          "n_truth_series": s_tp + s_fn}

    per_kind = {}
    for kind, (tp, fp, fn) in sorted(k.items()):
        kp, kr, kf = _prf(tp, fp, fn)
        per_kind[kind] = {"precision": kp, "recall": kr, "f1": kf,
                          "support": tp + fn, "unreliable": (tp + fn) < MIN_SUPPORT}
    tp = sum(v[0] for v in k.values())
    fp = sum(v[1] for v in k.values())
    fn = sum(v[2] for v in k.values())
    op, orr, of = _prf(tp, fp, fn)
    e6 = {"precision": op, "recall": orr, "f1": of, "per_kind": per_kind,
          "n_truth_anomalies": tp + fn}

    rob = {"false_flags_on_negatives": neg_flags,
           "negatives_in_series": neg_series, "n_txns": n_txns}
    return {"E5": e5, "E6": e6, "robustness": rob}
