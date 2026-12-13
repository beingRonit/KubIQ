from statistics import median

from pipeline.financial_analytics.src.analytics.anomaly import detect_anomalies
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.insights import KIND_ORDER, generate_insights, inr
from pipeline.financial_analytics.src.analytics.recurring import detect_recurring
from pipeline.financial_analytics.src.analytics.refunds import link_refunds
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns


def _run():
    txns = link_refunds(dedup(load_fake_txns()))
    s = detect_recurring(txns)
    return txns, generate_insights(txns, s, detect_anomalies(txns, s))


def test_evidence_valid_and_kinds_known():
    txns, ins = _run()
    ids = {t.email_id for t in txns}
    assert ins
    for i in ins:
        assert i.kind in KIND_ORDER
        assert i.evidence_transaction_ids and set(i.evidence_transaction_ids) <= ids


def test_bill_increase_pct_matches_evidence():
    txns, ins = _run()
    by = {t.email_id: t for t in txns}
    b = next(i for i in ins if i.kind == "BILL_INCREASE")
    cur, *prior = [by[i] for i in b.evidence_transaction_ids]
    pct = round((cur.amount_paise / median(p.amount_paise for p in prior) - 1) * 100)
    assert f"{pct}% higher" in b.text and len(prior) == 3


def test_inr_grouping():
    assert inr(4_500_000) == "\u20b945,000" and inr(123_456_700) == "\u20b912,34,567"