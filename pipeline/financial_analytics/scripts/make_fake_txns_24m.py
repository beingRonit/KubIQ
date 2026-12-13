"""24-month synthetic user with injected yearly seasonality (for E8).
Seasonality is injected by us, so E8 here is a smoke test, not evidence."""
import csv
import random
from datetime import date
from pathlib import Path

rng = random.Random(7)
OUT = Path("tests/fixtures/fake_txns_24m.csv")
COLS = ["email_id", "direction", "amount_paise", "currency", "txn_date",
        "merchant_raw", "merchant_norm", "reference_id", "extraction_confidence",
        "category", "txn_type", "truth_dup_group", "truth_flag", "truth_series"]
rows, n = [], [0]

SUMMER = {4: 1.4, 5: 1.7, 6: 1.6}                 # electricity
FESTIVE = {10: 1.5, 11: 1.8, 12: 1.4}             # shopping / food


def add(d, direction, paise, raw, norm, cat, typ, flag="", series=""):
    n[0] += 1
    rows.append({"email_id": f"g{n[0]:04d}", "direction": direction,
                 "amount_paise": int(paise), "currency": "INR", "txn_date": d.isoformat(),
                 "merchant_raw": raw, "merchant_norm": norm, "reference_id": f"R{n[0]:05d}",
                 "extraction_confidence": 0.95, "category": cat, "txn_type": typ,
                 "truth_dup_group": "", "truth_flag": flag, "truth_series": series})


for k in range(24):
    y, m = 2024 + k // 12, k % 12 + 1
    salary = 6_000_000 if k < 12 else 6_600_000            # raise in year 2
    add(date(y, m, 1), "CREDIT", salary, "ACME CORP SAL", "acme corp", "Other", "SALARY",
        series="MONTHLY")
    add(date(y, m, 5), "DEBIT", 64_900 if k < 18 else 79_900, "NETFLIX.COM", "netflix",
        "Subscriptions", "SUBSCRIPTION", series="MONTHLY")
    bill = rng.randint(100_000, 120_000) * SUMMER.get(m, 1.0)
    add(date(y, m, 10), "DEBIT", bill, "TATA POWER", "tata power", "Utilities", "BILL",
        series="MONTHLY")
    for j in range(2):
        add(date(y, m, 8 + j * 10), "DEBIT", rng.randint(60_000, 100_000),
            "BIGBASKET", "bigbasket", "Groceries", "PURCHASE")
    add(date(y, m, 15), "DEBIT", rng.randint(25_000, 50_000) * FESTIVE.get(m, 1.0),
        "SWIGGY", "swiggy", "Food", "PURCHASE")
    add(date(y, m, 22), "DEBIT", rng.randint(30_000, 70_000) * FESTIVE.get(m, 1.0),
        "AJIO", "ajio", "Shopping", "PURCHASE")

add(date(2025, 3, 18), "DEBIT", 4_500_000, "AMAZON", "amazon", "Shopping", "PURCHASE",
    flag="SPIKE")

rows.sort(key=lambda r: r["txn_date"])
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)
print(f"wrote {len(rows)} rows -> {OUT}")
