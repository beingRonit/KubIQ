"""Regression tests for point-in-time-safe financial analytics anomaly features."""
from datetime import date, timedelta

import numpy as np
import pytest

from pipeline.financial_analytics.src.analytics.anomaly import detect_anomalies
from pipeline.financial_analytics.src.analytics.bills import detect_bill_increase
from pipeline.financial_analytics.src.contracts import Txn
from pipeline.financial_analytics.src.eval.e6_iforest import _iqr_flags, features


def _txn(email_id, day, amount, merchant="store"):
    return Txn(
        email_id=email_id,
        direction="DEBIT",
        amount_paise=amount,
        currency="INR",
        txn_date=day,
        merchant_raw=merchant,
        merchant_norm=merchant,
        reference_id=email_id,
        extraction_confidence=0.9,
        category="Food",
        txn_type="PURCHASE",
    )


def test_later_transactions_do_not_change_earlier_e6_features():
    history = [
        _txn(f"e{i}", (date(2025, 1, 1) + timedelta(days=5 * i)).isoformat(),
             10_000 + i * 2_000)
        for i in range(5)
    ]
    future = _txn("future", "2025-02-20", 500_000)

    _, before, _ = features(history)
    all_rows, after, _ = features(history + [future])
    first_index = next(i for i, txn in enumerate(all_rows) if txn.email_id == "e0")

    assert after[first_index].tolist() == before[0].tolist()


def test_future_rows_do_not_rewrite_anomaly_as_of_prefix():
    baseline = [
        _txn(f"b{i}", (date(2025, 1, 1) + timedelta(days=30 * i)).isoformat(),
             10_000, "grocer")
        for i in range(5)
    ]
    candidate = _txn("candidate", "2025-07-01", 40_000, "newshop")
    future = [
        _txn(f"f{i}", (date(2025, 8, 1) + timedelta(days=3 * i)).isoformat(),
             100_000, f"future{i}")
        for i in range(9)
    ]

    before = {a.email_id: a.kind for a in detect_anomalies(baseline + [candidate], series=[])}
    after = {a.email_id: a.kind for a in detect_anomalies(baseline + [candidate] + future, series=[])}

    assert after.get("candidate") == before.get("candidate")


def test_same_day_rows_do_not_gain_history_from_email_id_order():
    same_day = [
        _txn("a", "2025-03-10", 12_000, "same-shop"),
        _txn("b", "2025-03-10", 13_000, "same-shop"),
    ]

    _, matrix, _ = features(same_day)

    # With date-only timestamps, neither event is known to precede the other.
    # Merchant-history gap, first-seen flag, and 30-day prior count are columns 2-4.
    assert matrix[0, 2:].tolist() == matrix[1, 2:].tolist()


def test_shuffled_input_order_does_not_change_features_or_anomalies():
    rows = [
        _txn("a", "2025-01-01", 10_000, "grocer"),
        _txn("b", "2025-02-01", 10_000, "grocer"),
        _txn("c", "2025-03-01", 40_000, "new-shop"),
        _txn("d", "2025-03-01", 41_000, "new-shop"),
        _txn("e", "2025-04-01", 42_000, "new-shop"),
    ]

    def feature_map(items):
        deb, matrix, z = features(items)
        return {t.email_id: (matrix[i].tolist(), float(z[i]))
                for i, t in enumerate(deb)}

    def anomaly_map(items):
        return {a.email_id: (a.kind, a.score) for a in detect_anomalies(items)}

    assert feature_map(rows) == feature_map(list(reversed(rows)))
    assert anomaly_map(rows) == anomaly_map(list(reversed(rows)))


def test_same_time_new_merchant_group_uses_prior_history_for_all_members():
    history = [
        _txn("old-1", "2025-01-01", 10_000, "grocer"),
        _txn("old-2", "2025-02-01", 10_000, "grocer"),
    ]
    simultaneous = [
        _txn("new-a", "2025-04-10", 40_000, "new-shop"),
        _txn("new-b", "2025-04-10", 41_000, "new-shop"),
    ]
    later_repeat = _txn("new-c", "2025-04-11", 42_000, "new-shop")

    labels = {a.email_id: a.kind for a in detect_anomalies(history + simultaneous + [later_repeat])}

    assert labels["new-a"] == "NEW_MERCHANT"
    assert labels["new-b"] == "NEW_MERCHANT"
    assert labels.get("new-c") != "NEW_MERCHANT"


def test_same_day_email_id_changes_do_not_change_per_event_history_features():
    rows = [
        _txn("a", "2025-01-01", 10_000, "grocer"),
        _txn("b", "2025-02-01", 11_000, "grocer"),
        _txn("c", "2025-03-01", 12_000, "same-shop"),
        _txn("d", "2025-03-01", 13_000, "same-shop"),
    ]
    swapped = [
        rows[0], rows[1],
        _txn("z", "2025-03-01", 12_000, "same-shop"),
        _txn("y", "2025-03-01", 13_000, "same-shop"),
    ]

    def same_day_history_by_amount(items):
        deb, matrix, _ = features(items)
        return {txn.amount_paise: matrix[i, 2:].tolist()
                for i, txn in enumerate(deb) if txn.txn_date == "2025-03-01"}

    assert same_day_history_by_amount(rows) == same_day_history_by_amount(swapped)


def test_prior_only_amount_spike_baseline_and_future_append_invariance():
    history = [
        _txn(f"base-{i}", (date(2025, 1, 1) + timedelta(days=10 * i)).isoformat(),
             amount, "grocer")
        for i, amount in enumerate([10_000, 11_000, 9_000, 10_500, 9_500])
    ]
    spike = _txn("spike", "2025-03-01", 100_000, "grocer")
    later = [
        _txn(f"later-{i}", (date(2025, 4, 1) + timedelta(days=i)).isoformat(),
             500_000, f"later-{i}")
        for i in range(6)
    ]

    before = {a.email_id: a.kind for a in detect_anomalies(history + [spike])}
    after = {a.email_id: a.kind for a in detect_anomalies(history + [spike] + later)}

    assert before["spike"] == "AMOUNT_SPIKE"
    assert after["spike"] == before["spike"]

    deb_before, _, z_before = features(history + [spike])
    deb_after, _, z_after = features(history + [spike] + later)
    spike_before = next(i for i, txn in enumerate(deb_before) if txn.email_id == "spike")
    spike_after = next(i for i, txn in enumerate(deb_after) if txn.email_id == "spike")
    prior = [10_000, 11_000, 9_000, 10_500, 9_500]
    expected_z = (100_000 - np.mean(prior)) / np.std(prior)
    assert z_before[spike_before] == pytest.approx(expected_z)
    assert z_after[spike_after] == pytest.approx(expected_z)


def test_iqr_threshold_for_earlier_event_uses_prior_rows_only():
    history = [
        _txn(f"base-{i}", (date(2025, 1, 1) + timedelta(days=10 * i)).isoformat(),
             amount, "grocer")
        for i, amount in enumerate([10_000, 11_000, 9_000, 10_500, 9_500])
    ]
    candidate = _txn("candidate", "2025-03-01", 100_000, "grocer")
    future = _txn("future", "2025-04-01", 500_000, "grocer")

    before = _iqr_flags(history + [candidate], 1.5)
    after = _iqr_flags(history + [candidate, future], 1.5)

    assert before[-1]
    assert after[-2] == before[-1]


def test_unusual_frequency_uses_established_prior_series_not_future_rows():
    history = [
        _txn("month-1", "2025-01-05", 9_900, "ott"),
        _txn("month-2", "2025-02-05", 9_900, "ott"),
        _txn("month-3", "2025-03-05", 9_900, "ott"),
    ]
    extra = _txn("extra", "2025-03-07", 9_900, "ott")
    future = [
        _txn("month-4", "2025-04-05", 9_900, "ott"),
        _txn("month-5", "2025-05-05", 9_900, "ott"),
    ]

    before = {a.email_id: a.kind for a in detect_anomalies(history + [extra])}
    after = {a.email_id: a.kind for a in detect_anomalies(history + [extra] + future)}

    assert before["extra"] == "UNUSUAL_FREQUENCY"
    assert after["extra"] == before["extra"]


def test_same_day_bill_increases_do_not_use_each_other_as_history():
    history = [
        _txn(f"bill-{i}", day, 10_000, "power-co")
        for i, day in enumerate(("2024-10-01", "2024-11-01", "2024-12-01"))
    ]
    # Date-only data has no within-day ordering. Both candidates must use the
    # same three prior bills and the same immediately preceding prior bill.
    first = _txn("a-high", "2025-01-01", 100_000, "power-co")
    second = _txn("b-increase", "2025-01-01", 40_000, "power-co")
    for txn in (*history, first, second):
        txn.txn_type = "BILL"
        txn.category = "Utilities"

    labels = {a.email_id: a.kind for a in detect_anomalies(history + [first, second])}
    bill_anomalies, evidence = detect_bill_increase(history + [first, second])

    assert labels["a-high"] == "BILL_INCREASE"
    assert labels["b-increase"] == "BILL_INCREASE"
    assert {a.email_id for a in bill_anomalies} == {"a-high", "b-increase"}
    assert evidence == {
        "a-high": ["bill-0", "bill-1", "bill-2"],
        "b-increase": ["bill-0", "bill-1", "bill-2"],
    }


def test_conflicting_bills_on_latest_prior_date_do_not_use_email_id_as_order():
    history = [
        _txn("bill-0", "2024-10-01", 10_000, "power-co"),
        _txn("a-low", "2024-11-01", 10_000, "power-co"),
        _txn("z-high", "2024-11-01", 100_000, "power-co"),
    ]
    candidate = _txn("candidate", "2024-12-01", 40_000, "power-co")
    for txn in (*history, candidate):
        txn.txn_type = "BILL"
        txn.category = "Utilities"

    first = {a.email_id for a in detect_bill_increase(history + [candidate])[0]}
    swapped_ids = [history[0], _txn("z-low", "2024-11-01", 10_000, "power-co"),
                   _txn("a-high", "2024-11-01", 100_000, "power-co"), candidate]
    for txn in swapped_ids:
        txn.txn_type = "BILL"
        txn.category = "Utilities"
    second = {a.email_id for a in detect_bill_increase(swapped_ids)[0]}

    # The latest prior date has no known within-day predecessor, so this
    # immediate-jump rule is unevaluable regardless of lexical email IDs.
    assert first == second == set()


def test_insufficient_history_is_neutral_and_does_not_create_anomaly():
    only = _txn("first", "2025-01-01", 100_000, "first-shop")

    deb, matrix, z = features([only])

    assert deb == [only]
    assert np.allclose(matrix[0], [np.log1p(100_000), 0.0, 365.0, 1.0, 0.0])
    assert z.tolist() == [0.0]
    assert detect_anomalies([only]) == []


@pytest.mark.parametrize("bad_day", [None, "", "not-a-date"])
def test_missing_or_invalid_transaction_date_fails_explicitly(bad_day):
    txn = _txn("bad-date", "2025-01-01", 100)
    txn.txn_date = bad_day

    with pytest.raises(ValueError, match="txn_date"):
        features([txn])
    with pytest.raises(ValueError, match="txn_date"):
        detect_anomalies([txn])


def test_repeated_execution_is_deterministic():
    rows = [
        _txn("a", "2025-01-01", 10_000, "grocer"),
        _txn("b", "2025-02-01", 11_000, "grocer"),
        _txn("c", "2025-03-01", 40_000, "new-shop"),
    ]

    first = features(rows)
    second = features(rows)
    assert first[0] == second[0]
    assert np.array_equal(first[1], second[1])
    assert np.array_equal(first[2], second[2])
    assert detect_anomalies(rows) == detect_anomalies(rows)
