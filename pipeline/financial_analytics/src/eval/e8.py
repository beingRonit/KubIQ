"""E8 forecast backtest: seasonal-naive vs Exponential Smoothing (+ extra rows).

Rolling origin, step 1 month, initial window 12 months. Horizon 1 and 3:
  h1 = error of the 1-month-ahead forecast, h3 = error of the 3-months-ahead forecast.
Pipeline (dedup -> refunds) is re-run on history only at every fold: no future leakage.
MASE scale = in-sample MAE of the one-step naive forecast on the training window.
Targets: monthly expense and monthly net (income - expense), paise."""
from math import sqrt
from statistics import median

from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.forecast import (MODELS, SPEC_MODELS, TARGETS, _full_months, _ym,
                                    monthly_totals, predict_path)
from pipeline.financial_analytics.src.analytics.refunds import link_refunds

INITIAL_WINDOW = 12
HORIZONS = (1, 3)
MIN_FOLDS = 10       # fewer folds -> unreliable flag


def _prep(txns, threshold):
    return link_refunds(dedup(txns, threshold))


def _series(txns, months):
    tot = monthly_totals(txns)
    exp = [tot.get(m, {"expense": 0})["expense"] for m in months]
    net = [tot.get(m, {"income": 0})["income"] - tot.get(m, {"expense": 0})["expense"]
           for m in months]
    return {"expense": exp, "net": net}


def _naive_scale(y):
    d = [abs(b - a) for a, b in zip(y, y[1:])]
    return sum(d) / len(d) if d else 0.0


def _agg(errs, scaled):
    if not errs:
        return {"mae_paise": None, "rmse_paise": None, "mase": None, "medae_paise": None}
    return {"mae_paise": sum(errs) / len(errs),
            "rmse_paise": sqrt(sum(e * e for e in errs) / len(errs)),
            "mase": (sum(scaled) / len(scaled)) if scaled else None,
            "medae_paise": median(errs)}      # robust to one-off spikes


def evaluate(users, threshold=0.8, initial_window=INITIAL_WINDOW, models=MODELS):
    errs = {h: {m: {t: [] for t in TARGETS} for m in models} for h in HORIZONS}
    scl = {h: {m: {t: [] for t in TARGETS} for m in models} for h in HORIZONS}
    folds = {h: 0 for h in HORIZONS}

    for txns in users:
        full = _prep(list(txns), threshold)
        months = _full_months(full)
        actual = _series(full, months)
        for i in range(initial_window, len(months)):
            hist = _prep([t for t in txns if _ym(t) < months[i]], threshold)
            hmonths = _full_months(hist)
            train = _series(hist, hmonths)
            scale = {t: _naive_scale(train[t]) for t in TARGETS}
            paths = {m: predict_path(hist, m, max(HORIZONS)) for m in models}
            for h in HORIZONS:
                j = i + h - 1
                if j >= len(months):
                    continue
                folds[h] += 1
                for m in models:
                    for t in TARGETS:
                        e = abs(paths[m][t][h - 1] - actual[t][j])
                        errs[h][m][t].append(e)
                        if scale[t] > 0:
                            scl[h][m][t].append(e / scale[t])

    out = {"initial_window_months": initial_window, "n_folds": {f"h{h}": folds[h] for h in HORIZONS},
           "unreliable": min(folds.values()) < MIN_FOLDS,
           "mase_scale": "in-sample one-step naive MAE", "spec_models": list(SPEC_MODELS),
           "targets": {}}
    for t in TARGETS:
        out["targets"][t] = {}
        for h in HORIZONS:
            res = {m: _agg(errs[h][m][t], scl[h][m][t]) for m in models}
            sn, et = res["seasonal_naive"]["mae_paise"], res["ets"]["mae_paise"]
            res["ets_beats_seasonal_naive"] = (et < sn) if sn is not None and et is not None else None
            out["targets"][t][f"h{h}"] = res
    return out
