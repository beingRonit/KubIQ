from pathlib import Path

from pipeline.financial_analytics.src.eval.e6_iforest import features, make_users, run_e6, split_users
from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns

BASE = load_fake_txns(Path(__file__).resolve().parent / "fixtures" / "fake_txns_24m.csv")


def test_features_shape_and_first_seen():
    deb, X, z = features(BASE)
    assert X.shape == (len(deb), 5) and len(z) == len(deb)
    assert X[:, 3].min() == 0 and X[:, 3].max() == 1


def test_split_disjoint_and_spikes_injected():
    users = make_users(BASE, n=8)
    tr, va, te = split_users(users)
    ids = [id(u) for u in tr + va + te]
    assert len(ids) == len(set(ids)) == 8
    assert sum(t.truth_flag == "SPIKE" for t in users[0]) >= 3


def test_run_e6_deterministic_and_reports_verdict():
    tr, va, te = split_users(make_users(BASE, n=12))
    a, b = run_e6(tr, va, te), run_e6(tr, va, te)
    assert a == b
    assert isinstance(a["iforest_beats_baseline"], bool)
    assert a["tuned_on"] == "validation users only"