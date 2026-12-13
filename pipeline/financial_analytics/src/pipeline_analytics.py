from .analytics.anomaly import detect_anomalies
from .analytics.dedup import dedup
from .analytics.forecast import forecast
from .analytics.insights import generate_insights
from .analytics.recurring import detect_recurring
from .analytics.refunds import link_refunds
from .models.categorise import categorise


def run_analytics(txns, horizon=3, *, allow_cross_source_fallback=True):
    """financial analytics entry point. In: list[Txn] from extraction. Out: everything storage stores."""
    for t in txns:
        # Preserve explicit user corrections while still applying financial analytics's
        # category/type mapping to imported or uncorrected transactions.
        if not getattr(t, "preserve_category", getattr(t, "user_corrected", False)):
            t.category, t.txn_type, t.category_confidence = categorise(t)
    # A backend may disable the fuzzy fallback when it cannot establish the
    # source kinds required by the Build Pack. Exact/reference matching stays
    # available; threshold 2.0 makes the similarity fallback unreachable.
    txns = link_refunds(dedup(txns, threshold=0.8 if allow_cross_source_fallback else 2.0))
    series = detect_recurring(txns)
    anoms = detect_anomalies(txns, series)
    return {"txns": txns, "series": series, "anomalies": anoms,
            "forecast": forecast(txns, horizon),
            "insights": generate_insights(txns, series, anoms)}
