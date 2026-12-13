import json
from pipeline.financial_analytics.src.eval.metrics_writer import write_metric, per_class_report


def test_twice_no_corruption(tmp_path):
    p = tmp_path / "metrics.json"
    write_metric("E3", "synthetic_test", {"macro_f1": 0.8}, path=p, n_samples=500)
    write_metric("E3", "synthetic_test", {"macro_f1": 0.81}, path=p, n_samples=500)
    data = json.loads(p.read_text())
    assert data["experiments"]["E3"]["synthetic_test"]["macro_f1"] == 0.81
    assert data["seed"] == 42


def test_other_experiments_untouched(tmp_path):
    p = tmp_path / "metrics.json"
    write_metric("E3", "synthetic_test", {"macro_f1": 0.8}, path=p)
    data = json.loads(p.read_text())
    assert data["experiments"]["E4"]["synthetic_test"] is None


def test_unknown_experiment(tmp_path):
    import pytest
    with pytest.raises(KeyError):
        write_metric("E99", "x", {}, path=tmp_path / "m.json")


def test_unreliable_flag():
    rep = per_class_report(["a"] * 5 + ["b"] * 20,
                           ["a"] * 5 + ["b"] * 20, ["a", "b"])
    assert rep["a"]["unreliable"] is True
    assert rep["b"]["unreliable"] is False