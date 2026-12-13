from pipeline.financial_analytics.src.contracts import Txn
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pathlib import Path

from pipeline.financial_analytics.src.analytics.forecast import (MODELS, SPEC_MODELS, forecast, monthly_totals, predict,
                                    predict_path)
from pipeline.financial_analytics.src.analytics.refunds import link_refunds
from pipeline.financial_analytics.src.eval.e8 import evaluate
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns

FAKE24 = Path(__file__).resolve().parent / "fixtures" / "fake_txns_24m.csv"


def _t(eid, d, amt, norm, direction="DEBIT", typ="PURCHASE", cat="Food"):
    return Txn(eid, direction, amt, "INR", d, norm.upper(), norm, None, 0.9,
               category=cat, txn_type=typ)


def _prep(ts):
    return link_refunds(dedup(ts))


def test_monthly_totals_skip_transfers_and_net_refunds():
    ts = _prep([
        _t("p", "2025-01-03", 1000, "myntra", typ="PURCHASE"),
        _t("r", "2025-01-10", 1000, "myntra", direction="CREDIT", typ="REFUND"),
        _t("x", "2025-01-12", 5000, "self", typ="SELF_TRANSFER", cat="Transfer"),
        _t("s", "2025-01-01", 9000, "acme", direction="CREDIT", typ="SALARY", cat="Other"),
    ])
    m = monthly_totals(ts)["2025-01"]
    assert m == {"expense": 0, "income": 9000}


def test_forecast_shape_and_months():
    ts = _prep(load_fake_txns())
    fc = forecast(ts, 2)
    assert [(f.month, f.target) for f in fc] == [
        ("2026-01", "expense"), ("2026-01", "net"),
        ("2026-02", "expense"), ("2026-02", "net")]
    assert all(isinstance(f.value_paise, int) for f in fc)


def test_recurring_aware_uses_latest_price():
    ts = []
    for i, a in enumerate([64900] * 5 + [79900] * 2):
        ts.append(_t(f"n{i}", f"2025-0{i+1}-05", a, "netflix", typ="SUBSCRIPTION",
                     cat="Subscriptions"))
    ts = _prep(ts)
    assert predict(ts, "recurring_aware")["expense"] == 79900
    assert predict(ts, "last_month")["expense"] == 79900
    assert predict(ts, "mean3")["expense"] < 79900


def test_cancelled_series_not_projected():
    ts = [_t(f"n{i}", f"2025-0{i+1}-05", 9900, "ott", typ="SUBSCRIPTION",
             cat="Subscriptions") for i in range(3)]
    ts += [_t(f"o{i}", f"2025-0{i+4}-20", 100, "tea") for i in range(5)]
    ts = _prep(ts)
    assert predict(ts, "recurring_aware")["expense"] < 9900


def test_empty_and_zero_horizon():
    assert forecast([], 1) == [] and forecast(_prep(load_fake_txns()), 0) == []


def test_seasonal_naive_repeats_last_year():
    from pipeline.financial_analytics.src.analytics.forecast import _seasonal_naive
    y = list(range(100, 124))                 # 24 months
    assert _seasonal_naive(y, 3) == [y[12], y[13], y[14]]
    assert _seasonal_naive([5, 6, 7], 2) == [7, 7]       # < 12 months: last value


def test_ets_shapes_nonnegative_and_fallback():
    from pipeline.financial_analytics.src.analytics.forecast import _ets
    y = [100 + 10 * (i % 12) for i in range(24)]
    out = _ets(y, 3)
    assert len(out) == 3 and all(v == v for v in out)
    assert _ets([5, 6], 2) == [6, 6]                      # too short: last value


def test_predict_path_horizon_and_months():
    ts = _prep(load_fake_txns(FAKE24))
    for m in MODELS:
        p = predict_path(ts, m, 3)
        assert len(p["expense"]) == 3 and len(p["net"]) == 3
        assert all(v >= 0 for v in p["expense"])
    fc = forecast(ts, 3, model="seasonal_naive")
    assert [f.month for f in fc[::2]] == ["2026-01", "2026-02", "2026-03"]


def test_backtest_folds_and_no_leak():
    r = evaluate([load_fake_txns(FAKE24)])
    assert r["n_folds"] == {"h1": 12, "h3": 10}          # 24 months, window 12
    assert r["unreliable"] is False
    assert set(r["targets"]) == {"expense", "net"}
    for t in r["targets"].values():
        for h in t.values():
            for m in SPEC_MODELS:
                assert h[m]["mae_paise"] is not None and h[m]["rmse_paise"] >= h[m]["mae_paise"]
            assert isinstance(h["ets_beats_seasonal_naive"], bool)


def test_backtest_fixture_12m_has_no_folds():
    r = evaluate([load_fake_txns()])
    assert r["n_folds"] == {"h1": 0, "h3": 0} and r["unreliable"] is True


def test_seasonal_naive_wins_on_clean_seasonality():
    # exact yearly repeat: seasonal-naive error must be 0 in year 2 folds
    ts = []
    for k in range(24):
        y, m = 2024 + k // 12, k % 12 + 1
        ts.append(_t(f"x{k}", f"{y}-{m:02d}-10", 10000 * m, "shop", typ="PURCHASE"))
    r = evaluate([ts])
    assert r["targets"]["expense"]["h1"]["seasonal_naive"]["mae_paise"] == 0
