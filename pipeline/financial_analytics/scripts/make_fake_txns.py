import csv
import random
from datetime import date, timedelta
from pathlib import Path

random.seed(42)
OUT = Path("tests/fixtures/fake_txns.csv")
COLS = ["email_id", "direction", "amount_paise", "currency", "txn_date",
        "merchant_raw", "merchant_norm", "reference_id", "extraction_confidence",
        "category", "txn_type", "truth_dup_group", "truth_flag", "truth_series"]

rows = []
_n = [0]


def add(d, direction, paise, raw, norm, ref, cat, typ, dup="", flag="", series=""):
    _n[0] += 1
    rows.append({
        "email_id": f"e{_n[0]:04d}", "direction": direction,
        "amount_paise": paise, "currency": "INR", "txn_date": d.isoformat(),
        "merchant_raw": raw, "merchant_norm": norm, "reference_id": ref or "",
        "extraction_confidence": 0.95, "category": cat, "txn_type": typ,
        "truth_dup_group": dup, "truth_flag": flag, "truth_series": series,
    })


for m in range(1, 13):
    first = date(2025, m, 1)
    # salary
    add(first, "CREDIT", 6_000_000, "ACME CORP SAL", "acme corp", None,
        "Other", "SALARY", series="MONTHLY")
    # netflix, price hike from month 7
    price = 64_900 if m < 7 else 79_900
    add(date(2025, m, 5), "DEBIT", price, "NETFLIX.COM", "netflix", None,
        "Subscriptions", "SUBSCRIPTION",
        flag="PRICE_HIKE" if m == 7 else "", series="MONTHLY")
    # electricity, bill increase in month 12
    bill = random.randint(120_000, 140_000) if m < 12 else 195_000
    add(date(2025, m, 10), "DEBIT", bill, "TATA POWER", "tata power", None,
        "Utilities", "BILL", flag="BILL_INCREASE" if m == 12 else "",
        series="MONTHLY")
    # groceries x2
    for k in range(2):
        add(date(2025, m, 8 + k * 10), "DEBIT", random.randint(60_000, 120_000),
            "BIGBASKET", "bigbasket", None, "Groceries", "PURCHASE")
    # food
    add(date(2025, m, 15), "DEBIT", random.randint(25_000, 60_000),
        "SWIGGY", "swiggy", None, "Food", "PURCHASE")

# fill: uber, pharmacy, shopping
fills = [("UBER", "uber", "Travel"), ("APOLLO PHARMACY", "apollo pharmacy", "Health"),
         ("AJIO", "ajio", "Shopping")]
for i in range(13):
    raw, norm, cat = fills[i % 3]
    add(date(2025, 1 + i % 12, 20 + i % 7), "DEBIT", random.randint(20_000, 80_000),
        raw, norm, None, cat, "PURCHASE")

# transfers (excluded from totals)
add(date(2025, 3, 12), "DEBIT", 500_000, "SELF A/C", "self", "UPI9001",
    "Transfer", "SELF_TRANSFER")
add(date(2025, 3, 12), "CREDIT", 500_000, "SELF A/C", "self", "UPI9002",
    "Transfer", "SELF_TRANSFER")
add(date(2025, 6, 2), "DEBIT", 100_000, "RAHUL K", "rahul k", "UPI9003",
    "Transfer", "P2P_TRANSFER")
add(date(2025, 9, 2), "DEBIT", 150_000, "PRIYA S", "priya s", "UPI9004",
    "Transfer", "P2P_TRANSFER")

# refund pair: purchase + linked refund
add(date(2025, 4, 3), "DEBIT", 249_900, "MYNTRA", "myntra", "MYN5551",
    "Shopping", "PURCHASE", flag="REFUND_ORIGIN")
add(date(2025, 4, 12), "CREDIT", 249_900, "MYNTRA REFUND", "myntra", "MYN5551R",
    "Shopping", "REFUND", flag="REFUND")

# spike
add(date(2025, 8, 18), "DEBIT", 4_500_000, "AMAZON", "amazon", "AMZ7771",
    "Shopping", "PURCHASE", flag="SPIKE")

# duplicates: same ref id, different email source (bank vs merchant)
for g, ref in enumerate(["DUP1001", "DUP1002", "DUP1003", "DUP1004", "DUP1005"], 1):
    d = date(2025, 2 + g, 14)
    amt = random.randint(30_000, 90_000)
    add(d, "DEBIT", amt, "ZOMATO", "zomato", ref, "Food", "PURCHASE", dup=f"G{g}")
    add(d + timedelta(days=g % 2), "DEBIT", amt, "ZOMATO ORDER", "zomato", ref,
        "Food", "PURCHASE", dup=f"G{g}")

# hard negative: same day, amount, merchant, different ref ids -> must NOT merge
d = date(2025, 10, 7)
add(d, "DEBIT", 35_000, "CHAI POINT", "chai point", "HN1", "Food", "PURCHASE",
    flag="HARD_NEG")
add(d, "DEBIT", 35_000, "CHAI POINT", "chai point", "HN2", "Food", "PURCHASE",
    flag="HARD_NEG")
# hard negative, missing refs
add(d, "DEBIT", 18_000, "METRO CARD", "metro card", None, "Travel", "PURCHASE",
    flag="HARD_NEG")
add(d, "DEBIT", 18_000, "METRO CARD", "metro card", None, "Travel", "PURCHASE",
    flag="HARD_NEG")

rows.sort(key=lambda r: r["txn_date"])
OUT.parent.mkdir(parents=True, exist_ok=True)
with open(OUT, "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=COLS)
    w.writeheader()
    w.writerows(rows)
print(f"wrote {len(rows)} rows -> {OUT}")
