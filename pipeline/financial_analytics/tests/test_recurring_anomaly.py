import pytest

from pipeline.financial_analytics.src.contracts import Txn
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.refunds import link_refunds
from pipeline.financial_analytics.src.analytics.recurring import detect_recurring
from pipeline.financial_analytics.src.analytics.anomaly import detect_anomalies
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns


def _t(eid, d, amt, norm, typ="SUBSCRIPTION", cat="Subscriptions", direction="DEBIT", ref=None):
    return Txn(eid, direction, amt, "INR", d, norm.upper(), norm, ref, 0.9,
               category=cat, txn_type=typ)


def _run(txns):
    txns = link_refunds(dedup(txns))
    s = detect_recurring(txns)
    return txns, s, detect_anomalies(txns, s)


def test_month_end_stays_monthly():
    ts = [_t("a", "2025-01-31", 10000, "gym"), _t("b", "2025-02-28", 10000, "gym"),
          _t("c", "2025-03-31", 10000, "gym")]
    _, s, _ = _run(ts)
    assert len(s) == 1 and s[0].period == "MONTHLY"


def test_two_txns_no_series():
    _, s, a = _run([_t("a", "2025-01-05", 100, "x"), _t("b", "2025-02-05", 100, "x")])
    assert s == [] and a == []


def test_subscription_price_change_is_step_not_anomaly():
    amts = [64900] * 5 + [79900] * 2
    ts = [_t(f"e{i}", f"2025-0{i+1}-05", a, "netflix") for i, a in enumerate(amts)]
    _, s, a = _run(ts)
    assert s[0].typical_amount_paise == 79900
    assert a == []


def test_transfer_not_recurring():
    ts = [_t(f"e{i}", f"2025-0{i+1}-05", 500000, "self", typ="SELF_TRANSFER", cat="Transfer")
          for i in range(4)]
    _, s, _ = _run(ts)
    assert s == []


def test_missing_ref_hard_negative_no_crash_no_series():
    ts = [_t("a", "2025-10-07", 18000, "metro", typ="PURCHASE", cat="Travel"),
          _t("b", "2025-10-07", 18000, "metro", typ="PURCHASE", cat="Travel")]
    _, s, _ = _run(ts)
    assert s == []


def test_double_charge_in_series():
    ts = [_t("a", "2025-01-05", 9900, "ott"), _t("b", "2025-02-05", 9900, "ott"),
          _t("c", "2025-03-05", 9900, "ott"), _t("d", "2025-03-07", 9900, "ott", ref="X2")]
    _, _, a = _run(ts)
    assert [x.kind for x in a] == ["UNUSUAL_FREQUENCY"]


def test_cancelled_status():
    ts = [_t(f"e{i}", f"2025-0{i+1}-05", 9900, "ott") for i in range(3)]
    ts.append(_t("z", "2025-09-01", 100, "other", typ="PURCHASE", cat="Food"))
    _, s, _ = _run(ts)
    assert s[0].status == "POSSIBLY_CANCELLED"


@pytest.mark.parametrize(("series_id", "other_amount"), [
    ("U009-S057", 330100),
    ("U013-S085", 85700),
    ("U018-S119", 100600),
    ("U045-S304", 41200),
])
def test_flagged_annual_bill_mapping_ignores_same_date_other(series_id, other_amount):
    bill_2025 = _t(f"{series_id}-2025", "2025-01-20", 240000,
                   "sureharbor", typ="BILL", cat="Insurance")
    bill_2026 = _t(f"{series_id}-2026", "2026-01-20", 240000,
                   "sureharbor", typ="BILL", cat="Insurance")
    collision = _t(f"{series_id}-other", "2025-01-20", other_amount,
                   "sureharbor", typ="OTHER", cat="Other")

    series = detect_recurring([bill_2025, bill_2026, collision])

    assert len(series) == 1
    assert series[0].period == "ANNUAL"
    assert series[0].typical_amount_paise == 240000
    assert series[0].txn_email_ids == [bill_2025.email_id, bill_2026.email_id]


def test_annual_bill_mapping_uses_type_not_only_amount_and_date():
    bill_2025 = _t("bill-2025", "2025-01-20", 240000,
                   "sureharbor", typ="BILL", cat="Insurance")
    bill_2026 = _t("bill-2026", "2026-01-20", 240000,
                   "sureharbor", typ="BILL", cat="Insurance")
    same_amount_other = _t("other-2025", "2025-01-20", 240000,
                           "sureharbor", typ="OTHER", cat="Other")

    series = detect_recurring([bill_2025, bill_2026, same_amount_other])

    assert len(series) == 1
    assert series[0].txn_email_ids == ["bill-2025", "bill-2026"]


def test_fixture_series_and_anomalies():
    txns, s, a = _run(load_fake_txns())
    assert {x.merchant_norm for x in s} == {"acme corp", "netflix", "tata power"}
    got = {x.email_id: x.kind for x in a}
    truth = {t.email_id: t.truth_flag for t in txns
             if t.truth_flag in {"SPIKE", "BILL_INCREASE"}}
    want = {k: {"SPIKE": "AMOUNT_SPIKE"}.get(v, v) for k, v in truth.items()}
    assert set(want.values()) == {"AMOUNT_SPIKE", "BILL_INCREASE"}
    assert got == want
