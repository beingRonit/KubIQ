import json

from pipeline.financial_analytics.src.eval.e5_e7 import evaluate
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.eval.metrics_writer import write_metric


def test_fixture_perfect_smoke():
    r = evaluate([load_fake_txns()])
    assert r["E5"]["series_f1"] == 1.0 and r["E5"]["period_accuracy"] == 1.0
    assert r["E5"]["n_truth_series"] == 3
    assert r["E6"]["f1"] == 1.0 and r["E6"]["n_truth_anomalies"] == 1
    assert all(v["unreliable"] for v in r["E6"]["per_kind"].values())  # support 1


def test_robustness_zero_false_flags():
    r = evaluate([load_fake_txns()])["robustness"]
    assert r["false_flags_on_negatives"] == 0 and r["negatives_in_series"] == 0


def test_two_users_independent():
    r = evaluate([load_fake_txns(), load_fake_txns()])
    assert r["E5"]["n_truth_series"] == 6 and r["E6"]["n_truth_anomalies"] == 2


def test_write_e5_e6(tmp_path):
    p = tmp_path / "m.json"
    r = evaluate([load_fake_txns()])
    for e in ("E5", "E6"):
        write_metric(e, "synthetic_test", r[e], path=p)
    d = json.loads(p.read_text())["experiments"]
    assert d["E5"]["synthetic_test"]["series_f1"] == 1.0
