
import csv
import json
from pathlib import Path
from datetime import date
from calendar import monthrange

OUT = Path("tests/fixtures/independent_analytics")
OUT.mkdir(parents=True, exist_ok=True)

transactions = []
scenarios = []


def add(profile, txn_id, day, amount, merchant, category, txn_type,
        direction="DEBIT"):

    date.fromisoformat(day)

    transactions.append({
        "profile_id": profile,
        "email_id": txn_id,
        "direction": direction,
        "amount_paise": amount * 100,
        "currency": "INR",
        "txn_date": day,
        "merchant_raw": merchant,
        "merchant_norm": merchant.lower().replace(" ", "_"),
        "reference_id": None,
        "extraction_confidence": 1.0,
        "category": category,
        "txn_type": txn_type,
        "category_confidence": 1.0,
        "source_kind": "bank",
    })


def add_monthly(profile, prefix, merchant, category, txn_type,
                amount, start_year=2026, start_month=1, count=6,
                day=5):

    for i in range(count):
        month_index = start_month - 1 + i
        year = start_year + month_index // 12
        month = month_index % 12 + 1
        actual_day = min(day, monthrange(year, month)[1])

        add(
            profile,
            f"{prefix}_{i+1:02d}",
            date(year, month, actual_day).isoformat(),
            amount,
            merchant,
            category,
            txn_type,
        )


def scenario(profile, expected, description):
    scenarios.append({
        "profile_id": profile,
        "expected_insights": expected,
        "description": description,
    })


# ============================================================
# P01: Electricity bill increase
# Expected public insight: BILL_INCREASE
# ============================================================

add_monthly(
    "P01", "P01_ELECTRICITY", "Tata Power",
    "Utilities", "BILL", 1000, count=3
)

add(
    "P01", "P01_ELECTRICITY_04", "2026-04-05",
    1700, "Tata Power", "Utilities", "BILL"
)

scenario(
    "P01", ["BILL_INCREASE"],
    "Electricity bill rises substantially after three stable bills."
)


# ============================================================
# P02: Unusual amount spike
# Internal anomaly: AMOUNT_SPIKE
# Expected public insight: UNUSUAL_SPEND
# ============================================================

for i, amount in enumerate([180, 210, 195, 220, 185, 205], 1):
    add(
        "P02", f"P02_FOOD_{i:02d}",
        date(2026, 1, 5 + (i - 1) * 4).isoformat(),
        amount, "Swiggy", "Food", "PURCHASE"
    )

add(
    "P02", "P02_FOOD_SPIKE", "2026-02-10",
    1400, "Swiggy", "Food", "PURCHASE"
)

scenario(
    "P02", ["UNUSUAL_SPEND"],
    "An unusually large food transaction compared with prior food spending."
)


# ============================================================
# P03: Expensive new merchant
# Internal anomaly: NEW_MERCHANT
# Expected public insight: UNUSUAL_SPEND
# ============================================================

for i, amount in enumerate([200, 240, 220, 190, 250, 210], 1):
    add(
        "P03", f"P03_NORMAL_{i:02d}",
        date(2026, 1, 5 + (i - 1) * 4).isoformat(),
        amount, "Local Market", "Groceries", "PURCHASE"
    )

add(
    "P03", "P03_NEW_MERCHANT",
    "2026-04-15", 2500,
    "Luxury Store", "Shopping", "PURCHASE"
)

scenario(
    "P03", ["UNUSUAL_SPEND"],
    "A high-value first transaction at a new merchant."
)


# ============================================================
# P04: Unexpected extra subscription charge
# Internal anomaly: UNUSUAL_FREQUENCY
# Expected public insight: UNUSUAL_SPEND
# ============================================================

add_monthly(
    "P04", "P04_STREAM", "Cloud Stream",
    "Entertainment", "SUBSCRIPTION", 499,
    start_month=1, count=3, day=5
)

add(
    "P04", "P04_STREAM_EXTRA", "2026-03-12",
    499, "Cloud Stream", "Entertainment", "SUBSCRIPTION"
)

scenario(
    "P04", ["UNUSUAL_SPEND"],
    "An extra subscription charge arrives unusually soon after the normal charge."
)


# ============================================================
# P05: Subscription possibly cancelled
# Expected public insight: POSSIBLY_CANCELLED
# ============================================================

add_monthly(
    "P05", "P05_MUSIC", "Music Plus",
    "Entertainment", "SUBSCRIPTION", 299,
    start_month=1, count=3, day=5
)

add(
    "P05", "P05_LATER_ACTIVITY", "2026-06-25",
    100, "Local Store", "Groceries", "PURCHASE"
)

scenario(
    "P05", ["POSSIBLY_CANCELLED"],
    "A previously monthly subscription has not appeared for an extended period."
)


# ============================================================
# P06: Forgotten subscription
# Expected public insight: FORGOTTEN_SUBSCRIPTION
# ============================================================

add_monthly(
    "P06", "P06_VIDEO", "Video Club",
    "Entertainment", "SUBSCRIPTION", 199,
    start_month=1, count=6, day=5
)

scenario(
    "P06", ["FORGOTTEN_SUBSCRIPTION"],
    "A subscription has accumulated six monthly charges."
)


# ============================================================
# P07: Category spending shift
# Expected public insight: TOP_CATEGORY_SHIFT
# ============================================================

add(
    "P07", "P07_FOOD_PREV_1", "2026-04-05",
    1000, "Restaurant One", "Food", "PURCHASE"
)

add(
    "P07", "P07_FOOD_PREV_2", "2026-04-15",
    1000, "Restaurant Two", "Food", "PURCHASE"
)

add(
    "P07", "P07_FOOD_CUR_1", "2026-05-05",
    1500, "Restaurant One", "Food", "PURCHASE"
)

add(
    "P07", "P07_FOOD_CUR_2", "2026-05-15",
    2000, "Restaurant Two", "Food", "PURCHASE"
)

scenario(
    "P07", ["TOP_CATEGORY_SHIFT"],
    "Food spending increases by 75 percent between consecutive months."
)


# ============================================================
# P08: Normal financial behaviour
# Negative control: no insight expected
# ============================================================

add_monthly(
    "P08", "P08_SALARY", "Employer Salary",
    "Income", "SALARY", 40000,
    start_month=1, count=6, day=1
)

for month in range(1, 7):
    add(
        "P08", f"P08_GROCERY_{month:02d}",
        date(2026, month, 10).isoformat(),
        1000 + (month % 3) * 50,
        "Local Grocery", "Groceries", "PURCHASE"
    )

    add(
        "P08", f"P08_FOOD_{month:02d}",
        date(2026, month, 18).isoformat(),
        300 + (month % 2) * 20,
        "Local Cafe", "Food", "PURCHASE"
    )

scenario(
    "P08", [],
    "Stable income and ordinary expenses; no unusual event expected."
)


# ============================================================
# VALIDATION
# ============================================================

transactions.sort(
    key=lambda x: (
        x["profile_id"],
        x["txn_date"],
        x["email_id"]
    )
)

ids = [t["email_id"] for t in transactions]

if len(ids) != len(set(ids)):
    raise ValueError("Duplicate transaction IDs found.")

profile_ids = {s["profile_id"] for s in scenarios}
transaction_profiles = {t["profile_id"] for t in transactions}

if profile_ids != transaction_profiles:
    raise ValueError("Scenario profiles and transaction profiles do not match.")

if len(scenarios) != 8:
    raise ValueError("Expected exactly 8 benchmark profiles.")

if len(transactions) != 54:
    raise ValueError(
        f"Expected 54 transactions, generated {len(transactions)}."
    )


# ============================================================
# SAVE TRANSACTIONS CSV
# ============================================================

csv_path = OUT / "transactions.csv"

with csv_path.open("w", newline="", encoding="utf-8") as f:
    writer = csv.DictWriter(
        f,
        fieldnames=transactions[0].keys()
    )
    writer.writeheader()
    writer.writerows(transactions)


# ============================================================
# SAVE EXPECTED SCENARIOS
# ============================================================

expected_path = OUT / "expected_scenarios.json"

expected_path.write_text(
    json.dumps(
        {
            "dataset": "KubIQ Independent financial analytics Benchmark",
            "version": "1.0",
            "synthetic": True,
            "profiles": scenarios,
        },
        indent=2
    ),
    encoding="utf-8"
)


# ============================================================
# SAVE MANIFEST
# ============================================================

manifest = {
    "dataset": "KubIQ Independent financial analytics Benchmark",
    "version": "1.0",
    "synthetic": True,
    "profiles": len(scenarios),
    "transactions": len(transactions),
    "currency": "INR",
    "amount_unit": "paise",
    "files": [
        "transactions.csv",
        "expected_scenarios.json",
    ],
}

(OUT / "manifest.json").write_text(
    json.dumps(manifest, indent=2),
    encoding="utf-8"
)


# ============================================================
# FINAL REPORT
# ============================================================

print("=" * 55)
print("KubIQ INDEPENDENT financial analytics DATASET GENERATED")
print("=" * 55)
print("Profiles:", len(scenarios))
print("Transactions:", len(transactions))
print("Unique IDs:", len(set(ids)))
print()
print("EXPECTED PUBLIC INSIGHTS:")

for item in scenarios:
    print(
        item["profile_id"],
        "->",
        item["expected_insights"] or "NO INSIGHT (NEGATIVE CONTROL)"
    )

print()
print("CSV:", csv_path)
print("Expected scenarios:", expected_path)
print("Manifest:", OUT / "manifest.json")
print("=" * 55)
