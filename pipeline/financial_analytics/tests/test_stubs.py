from pipeline.financial_analytics.src.eval.fixtures import load_fake_txns
from pipeline.financial_analytics.src.models.categorise import categorise
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.refunds import link_refunds
from pipeline.financial_analytics.src.analytics.recurring import detect_recurring
from pipeline.financial_analytics.src.analytics.anomaly import detect_anomalies
from pipeline.financial_analytics.src.analytics.forecast import forecast
from pipeline.financial_analytics.src.analytics.insights import generate_insights


def test_fixture_loads():
    txns = load_fake_txns()
    assert 95 <= len(txns) <= 120
    assert all(isinstance(t.amount_paise, int) for t in txns)


def test_stubs_run_end_to_end():
    txns = load_fake_txns()
    cat, typ, conf = categorise(txns[0])
    assert isinstance(cat, str) and isinstance(typ, str)
    txns = link_refunds(dedup(txns))
    series = detect_recurring(txns)
    anoms = detect_anomalies(txns)
    assert isinstance(forecast(txns, 1), list)
    assert isinstance(generate_insights(txns, series, anoms), list)