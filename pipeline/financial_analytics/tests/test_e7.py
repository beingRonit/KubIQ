from pipeline.financial_analytics.src.contracts import Txn
from pipeline.financial_analytics.src.analytics.bills import detect_bill_increase
from pipeline.financial_analytics.src.eval.e7 import evaluate, tune_pct
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns


def _bill(eid, d, amt, norm="tata power", flag=None):
    t = Txn(eid, "DEBIT", amt, "INR", d, norm.upper(), norm, None, 0.9,
            category="Utilities", txn_type="BILL")
    t.truth_flag = flag
    return t


def _series(amts, flag_idx=None):
    return [_bill(f"b{i}", f"2025-{i+1:02d}-10", a,
                  flag="BILL_INCREASE" if i == flag_idx else None)
            for i, a in enumerate(amts)]


def test_increase_flagged_with_prior_ids():
    ts = _series([100, 102, 98, 101, 150])
    out, ev = detect_bill_increase(ts, pct=0.25)
    assert [a.email_id for a in out] == ["b4"]
    assert ev["b4"] == ["b1", "b2", "b3"]       # previous 3 bills = evidence


def test_step_flagged_once_not_every_following_bill():
    ts = _series([100, 100, 100, 100, 160, 160, 160])
    out, _ = detect_bill_increase(ts, pct=0.25)
    assert [a.email_id for a in out] == ["b4"]


def test_below_threshold_and_too_few_bills():
    assert detect_bill_increase(_series([100, 102, 98, 110]), pct=0.25)[0] == []
    assert detect_bill_increase(_series([100, 100, 300]), pct=0.25)[0] == []  # < 3 prior


def test_per_merchant_independent():
    ts = _series([100, 100, 100, 100]) + [
        _bill(f"w{i}", f"2025-{i+1:02d}-12", 5000, norm="water board") for i in range(4)]
    assert detect_bill_increase(ts, pct=0.25)[0] == []


def test_injected_outside_population_counts_as_miss():
    ts = _series([100, 100, 300], flag_idx=2)   # only 2 prior bills
    r = evaluate([ts], pct=0.25)
    assert r["tp"] == 0 and r["fn"] == 1 and r["recall"] == 0.0


def test_fixture_and_tuning():
    users = [load_fake_txns()]
    r = evaluate(users, tune_pct(users))
    assert r["precision"] == 1.0 and r["recall"] == 1.0
    assert r["n_injected"] == 1 and r["unreliable"] is True
