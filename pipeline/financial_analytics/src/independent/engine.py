
from pipeline.financial_analytics.src.analytics.dedup import dedup
from pipeline.financial_analytics.src.analytics.refunds import link_refunds
from pipeline.financial_analytics.src.analytics.recurring import detect_recurring
from pipeline.financial_analytics.src.analytics.anomaly import detect_anomalies
from pipeline.financial_analytics.src.analytics.insights import generate_insights

from pipeline.financial_analytics.src.independent.input import normalize_transactions


def run_independent_insights(rows, dedup_threshold=0.8):
    """
    Run the independent financial analytics insights engine.

    Accepts normalized transaction dictionaries from CSV,
    manual input, APIs, or other external data sources.

    Does not invoke email processing extraction, categorisation, or forecasting.
    """

    txns = normalize_transactions(rows)

    txns = dedup(txns, threshold=dedup_threshold)
    txns = link_refunds(txns)

    series = detect_recurring(txns)
    anomalies = detect_anomalies(txns, series)

    insights = generate_insights(
        txns,
        series,
        anomalies,
    )

    return {
        "transactions": txns,
        "recurring_series": series,
        "anomalies": anomalies,
        "insights": insights,
        "summary": {
            "input_transactions": len(rows),
            "processed_transactions": len(txns),
            "primary_transactions": sum(
                getattr(t, "is_primary", 1) == 1
                for t in txns
            ),
            "recurring_series": len(series),
            "anomalies": len(anomalies),
            "insights": len(insights),
        },
    }
