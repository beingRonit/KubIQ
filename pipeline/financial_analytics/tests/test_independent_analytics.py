
import csv
import json
from collections import defaultdict
from pathlib import Path

import pytest

# Absolute package imports so the module collects from the canonical
# project root (PYTHONPATH=.) as well as from this directory.
from pipeline.financial_analytics.src.independent.engine import run_independent_insights
from pipeline.financial_analytics.src.independent.input import normalize_transactions


PROJECT_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_DIR = PROJECT_ROOT / "tests" / "fixtures" / "independent_analytics"


def load_dataset():
    transactions_path = FIXTURE_DIR / "transactions.csv"
    expected_path = FIXTURE_DIR / "expected_scenarios.json"

    with transactions_path.open(
        "r", encoding="utf-8", newline=""
    ) as file:
        transactions = list(csv.DictReader(file))

    with expected_path.open(
        "r", encoding="utf-8"
    ) as file:
        expected = json.load(file)

    grouped = defaultdict(list)

    for transaction in transactions:
        grouped[transaction["profile_id"]].append(transaction)

    return grouped, expected


@pytest.fixture(scope="module")
def benchmark():
    return load_dataset()


def expected_kinds(expected, profile_id):
    for scenario in expected["profiles"]:
        if scenario["profile_id"] == profile_id:
            return set(scenario["expected_insights"])

    raise AssertionError(
        f"Missing expected scenario: {profile_id}"
    )


@pytest.mark.parametrize(
    "profile_id",
    ["P01", "P02", "P03", "P04", "P05", "P06", "P07", "P08"],
)
def test_benchmark_profile_matches_expected(benchmark, profile_id):
    grouped, expected = benchmark

    result = run_independent_insights(grouped[profile_id])

    actual = {
        insight.kind
        for insight in result["insights"]
    }

    expected_set = expected_kinds(expected, profile_id)

    assert actual == expected_set, (
        f"{profile_id}: expected {expected_set}, got {actual}"
    )


def test_all_insight_evidence_ids_belong_to_input(benchmark):
    grouped, _ = benchmark

    for profile_id, rows in grouped.items():
        result = run_independent_insights(rows)

        input_ids = {
            row["email_id"]
            for row in rows
        }

        for insight in result["insights"]:
            evidence_ids = set(
                insight.evidence_transaction_ids
            )

            assert evidence_ids, (
                f"{profile_id}: empty evidence for {insight.kind}"
            )

            assert evidence_ids.issubset(input_ids), (
                f"{profile_id}: invalid evidence IDs for {insight.kind}"
            )


def test_negative_control_has_no_insights(benchmark):
    grouped, _ = benchmark

    result = run_independent_insights(grouped["P08"])

    assert result["insights"] == []
    assert result["summary"]["anomalies"] == 0


def test_input_rejects_duplicate_transaction_ids():
    rows = [
        {
            "email_id": "DUPLICATE_001",
            "direction": "DEBIT",
            "amount_paise": 10000,
            "txn_date": "2026-12-01",
        },
        {
            "email_id": "DUPLICATE_001",
            "direction": "DEBIT",
            "amount_paise": 20000,
            "txn_date": "2026-12-02",
        },
    ]

    with pytest.raises(ValueError):
        normalize_transactions(rows)


def test_input_rejects_invalid_transaction_amount():
    rows = [
        {
            "email_id": "INVALID_001",
            "direction": "DEBIT",
            "amount_paise": 0,
            "txn_date": "2026-12-01",
        }
    ]

    with pytest.raises(ValueError):
        normalize_transactions(rows)


def test_input_preserves_external_category():
    rows = [
        {
            "email_id": "DIRECT_001",
            "direction": "DEBIT",
            "amount_paise": 64900,
            "txn_date": "2026-12-05",
            "merchant_norm": "netflix",
            "category": "Entertainment",
            "txn_type": "SUBSCRIPTION",
        }
    ]

    transactions = normalize_transactions(rows)

    assert transactions[0].category == "Entertainment"
    assert transactions[0].preserve_category is True


def test_independent_engine_does_not_return_forecast(benchmark):
    grouped, _ = benchmark

    result = run_independent_insights(grouped["P01"])

    assert "forecast" not in result
