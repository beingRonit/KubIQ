import sys
import csv
import json
from pathlib import Path
from collections import Counter

# Resolve the financial analytics project root from this script's location.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from pipeline.financial_analytics.src.independent.engine import run_independent_insights

# ============================================================
# PATHS
# ============================================================

BASE = Path("tests/fixtures/independent_analytics")

CSV_PATH = BASE / "transactions.csv"
EXPECTED_PATH = BASE / "expected_scenarios.json"

REPORT_PATH = BASE / "evaluation_report.json"


# ============================================================
# LOAD DATASET
# ============================================================

if not CSV_PATH.exists():
    raise FileNotFoundError(f"Dataset not found: {CSV_PATH}")

if not EXPECTED_PATH.exists():
    raise FileNotFoundError(f"Expected scenarios not found: {EXPECTED_PATH}")

with CSV_PATH.open("r", encoding="utf-8", newline="") as f:
    all_rows = list(csv.DictReader(f))

with EXPECTED_PATH.open("r", encoding="utf-8") as f:
    expected_data = json.load(f)


# Group transactions by synthetic profile
profiles = {}

for row in all_rows:
    profile_id = row["profile_id"]
    profiles.setdefault(profile_id, []).append(row)


# Expected insights indexed by profile
expected_profiles = {
    item["profile_id"]: item
    for item in expected_data["profiles"]
}


# ============================================================
# VALIDATE INPUT
# ============================================================

if set(profiles) != set(expected_profiles):
    raise ValueError(
        "Dataset profiles and expected scenario profiles do not match."
    )

all_ids = [row["email_id"] for row in all_rows]

if len(all_ids) != len(set(all_ids)):
    raise ValueError("Duplicate transaction IDs exist in the dataset.")

print("=" * 65)
print("KubIQ INDEPENDENT financial analytics EVALUATION")
print("=" * 65)

print("Dataset profiles:", len(profiles))
print("Dataset transactions:", len(all_rows))
print()


# ============================================================
# EVALUATE EACH PROFILE INDEPENDENTLY
# ============================================================

profile_results = []

true_positive = 0
false_positive = 0
false_negative = 0

valid_evidence = 0
invalid_evidence = 0
empty_evidence = 0

engine_errors = 0

for profile_id in sorted(profiles):

    rows = profiles[profile_id]
    scenario = expected_profiles[profile_id]

    expected = set(scenario["expected_insights"])
    input_ids = {row["email_id"] for row in rows}

    print("-" * 65)
    print(f"PROFILE: {profile_id}")
    print("Description:", scenario["description"])
    print("Input transactions:", len(rows))
    print("Expected insights:", sorted(expected) or "NONE")

    try:
        result = run_independent_insights(rows)

        insights = result["insights"]

        actual = {ins.kind for ins in insights}

        # Profile-level classification
        tp = expected & actual
        fp = actual - expected
        fn = expected - actual

        true_positive += len(tp)
        false_positive += len(fp)
        false_negative += len(fn)

        # Evidence validation
        evidence_results = []

        for insight in insights:

            evidence_ids = insight.evidence_transaction_ids

            if not evidence_ids:
                empty_evidence += 1
                evidence_results.append({
                    "kind": insight.kind,
                    "valid": False,
                    "reason": "No evidence transaction IDs",
                    "evidence_ids": [],
                })
                continue

            missing_ids = sorted(set(evidence_ids) - input_ids)

            if missing_ids:
                invalid_evidence += 1
                evidence_results.append({
                    "kind": insight.kind,
                    "valid": False,
                    "reason": "Evidence references unknown transactions",
                    "missing_ids": missing_ids,
                    "evidence_ids": evidence_ids,
                })
            else:
                valid_evidence += 1
                evidence_results.append({
                    "kind": insight.kind,
                    "valid": True,
                    "evidence_ids": evidence_ids,
                })

        # Serialize insight details
        insight_details = []

        for insight in insights:
            insight_details.append({
                "kind": insight.kind,
                "text": insight.text,
                "evidence_transaction_ids":
                    insight.evidence_transaction_ids,
            })

        profile_result = {
            "profile_id": profile_id,
            "description": scenario["description"],
            "input_transactions": len(rows),
            "expected_insights": sorted(expected),
            "actual_insights": sorted(actual),
            "true_positives": sorted(tp),
            "false_positives": sorted(fp),
            "false_negatives": sorted(fn),
            "passed": len(fp) == 0 and len(fn) == 0,
            "engine_summary": result["summary"],
            "insight_details": insight_details,
            "evidence_validation": evidence_results,
            "error": None,
        }

        print("Actual insights:", sorted(actual) or "NONE")
        print("True positives:", sorted(tp) or "NONE")
        print("False positives:", sorted(fp) or "NONE")
        print("Missed insights:", sorted(fn) or "NONE")
        print("Evidence valid:", sum(
            1 for item in evidence_results if item["valid"]
        ), "/", len(evidence_results))

        print("RESULT:", "PASS" if profile_result["passed"] else "FAIL")

    except Exception as exc:

        engine_errors += 1

        false_negative += len(expected)

        profile_result = {
            "profile_id": profile_id,
            "description": scenario["description"],
            "input_transactions": len(rows),
            "expected_insights": sorted(expected),
            "actual_insights": [],
            "true_positives": [],
            "false_positives": [],
            "false_negatives": sorted(expected),
            "passed": False,
            "engine_summary": None,
            "insight_details": [],
            "evidence_validation": [],
            "error": f"{type(exc).__name__}: {exc}",
        }

        print("ENGINE ERROR:", repr(exc))
        print("RESULT: FAIL")

    profile_results.append(profile_result)
    print()


# ============================================================
# CALCULATE METRICS
# ============================================================

total_expected = true_positive + false_negative
total_detected = true_positive + false_positive

precision = (
    true_positive / total_detected
    if total_detected else 0.0
)

recall = (
    true_positive / total_expected
    if total_expected else 0.0
)

f1 = (
    2 * precision * recall / (precision + recall)
    if precision + recall else 0.0
)

profile_passes = sum(
    1 for item in profile_results if item["passed"]
)

negative_control = next(
    (
        item for item in profile_results
        if item["profile_id"] == "P08"
    ),
    None
)

negative_control_clean = (
    negative_control is not None
    and len(negative_control["actual_insights"]) == 0
    and negative_control["error"] is None
)


# ============================================================
# FINAL REPORT
# ============================================================

report = {
    "dataset": expected_data["dataset"],
    "dataset_version": expected_data["version"],
    "synthetic": True,

    "totals": {
        "profiles": len(profiles),
        "transactions": len(all_rows),
        "profiles_passed": profile_passes,
        "profiles_failed": len(profiles) - profile_passes,
        "engine_errors": engine_errors,
    },

    "metrics": {
        "true_positives": true_positive,
        "false_positives": false_positive,
        "false_negatives": false_negative,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1_score": round(f1, 4),
    },

    "evidence": {
        "valid_insights": valid_evidence,
        "invalid_evidence_insights": invalid_evidence,
        "empty_evidence_insights": empty_evidence,
    },

    "negative_control": {
        "profile_id": "P08",
        "clean": negative_control_clean,
        "actual_insights": (
            negative_control["actual_insights"]
            if negative_control else None
        ),
    },

    "profile_results": profile_results,
}


REPORT_PATH.write_text(
    json.dumps(report, indent=2),
    encoding="utf-8"
)


# ============================================================
# CONSOLE SUMMARY
# ============================================================

print("=" * 65)
print("FINAL financial analytics BENCHMARK RESULTS")
print("=" * 65)

print(f"Profiles:             {len(profiles)}")
print(f"Transactions:         {len(all_rows)}")
print(f"Profiles passed:      {profile_passes}/{len(profiles)}")
print(f"Profiles failed:      {len(profiles) - profile_passes}")
print(f"Engine errors:        {engine_errors}")
print()

print("TRUE POSITIVES:", true_positive)
print("FALSE POSITIVES:", false_positive)
print("FALSE NEGATIVES:", false_negative)

print()
print(f"PRECISION: {precision:.4f}")
print(f"RECALL:    {recall:.4f}")
print(f"F1 SCORE:  {f1:.4f}")

print()
print("VALID EVIDENCE:", valid_evidence)
print("INVALID EVIDENCE:", invalid_evidence)
print("EMPTY EVIDENCE:", empty_evidence)

print()
print(
    "P08 NEGATIVE CONTROL:",
    "PASS" if negative_control_clean else "FAIL"
)

print()
print("REPORT SAVED:", REPORT_PATH)
print("=" * 65)
