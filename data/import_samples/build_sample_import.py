from __future__ import annotations

import json
import random
from pathlib import Path

OUT = Path(__file__).with_name("sample_import_payload.json")
PROFILE_ID_PLACEHOLDER = 2
rng = random.Random(20250101)
rows: list[dict] = []


def add(
    month: int,
    day: int,
    direction: str,
    rupees: int | float,
    merchant_raw: str,
    merchant_norm: str,
    reference_id: str | None,
    category: str,
    txn_type: str,
    source_key: str,
) -> None:
    rows.append(
        {
            "source_message_id": f"synth-2025-{month:02d}-{source_key}",
            "direction": direction,
            "amount_paise": int(round(rupees * 100)),
            "currency": "INR",
            "txn_date": f"2025-{month:02d}-{day:02d}",
            "merchant_raw": merchant_raw,
            "merchant_norm": merchant_norm,
            "reference_id": reference_id,
            "category": category,
            "txn_type": txn_type,
        }
    )


power_bills = [128000, 131000, 126000, 135000, 129000, 175000]

for month in range(1, 7):
    # Two income sources per month: 62,000 salary + 13,000 retainer = 75,000.
    add(month, 1, "CREDIT", 62000, "ACME CORP SALARY", "Acme Corp", None, "Other", "SALARY", "salary")
    add(month, 20, "CREDIT", 13000, "FREELANCE CLIENT PAYOUT", "Freelance Client", None, "Other", "OTHER_INCOME", "freelance")
    add(month, 2, "DEBIT", 18000, "LANDLORD RENT", "Landlord", None, "Other", "PURCHASE", "rent")
    add(month, 5, "DEBIT", 12500, "HDFC HOME LOAN EMI", "HDFC Home Loan", f"EMI-2025-{month:02d}", "EMI_Loan", "EMI", "home-loan-emi")
    add(month, 7, "DEBIT", 649 if month < 5 else 799, "NETFLIX.COM", "Netflix", None, "Subscriptions", "SUBSCRIPTION", "netflix")
    add(month, 9, "DEBIT", 299, "PRIME VIDEO", "Amazon Prime Video", None, "Subscriptions", "SUBSCRIPTION", "prime-video")
    add(month, 10, "DEBIT", power_bills[month - 1] / 100, "ADANI ELECTRICITY", "Adani Electricity", f"ADANI-2025-{month:02d}", "Utilities", "BILL", "adani-power")
    add(month, 11, "DEBIT", 999, "ACT FIBERNET", "ACT Fibernet", f"ACT-2025-{month:02d}", "Utilities", "BILL", "act-fibernet")
    add(month, 12, "DEBIT", 119, "SPOTIFY INDIA", "Spotify India", None, "Subscriptions", "SUBSCRIPTION", "spotify")
    add(month, 13, "DEBIT", 299, "JIOHOTSTAR", "JioHotstar", None, "Subscriptions", "SUBSCRIPTION", "jiohotstar")
    add(month, 14, "DEBIT", 149, "YOUTUBE PREMIUM", "YouTube Premium", None, "Subscriptions", "SUBSCRIPTION", "youtube-premium")
    add(month, 8, "DEBIT", rng.randint(850, 1250), "BIGBASKET", "BigBasket", None, "Groceries", "PURCHASE", "bigbasket")
    add(month, 22, "DEBIT", rng.randint(450, 900), "LOCAL MARKET", "Local Market", None, "Groceries", "PURCHASE", "local-market")
    add(month, 15, "DEBIT", rng.randint(260, 620), "SWIGGY", "Swiggy", None, "Food", "PURCHASE", "swiggy")
    if month in {1, 3, 4, 6}:
        add(month, 18, "DEBIT", rng.randint(160, 480), "UBER INDIA", "Uber India", None, "Travel", "PURCHASE", "uber")
    if month in {1, 2, 3, 5}:
        add(month, 24, "DEBIT", rng.randint(700, 2400), "AMAZON INDIA", "Amazon India", None, "Shopping", "PURCHASE", "amazon")

add(2, 20, "DEBIT", 780, "APOLLO PHARMACY", "Apollo Pharmacy", None, "Health", "PURCHASE", "apollo-pharmacy")
add(4, 20, "DEBIT", 1150, "APOLLO PHARMACY", "Apollo Pharmacy", None, "Health", "PURCHASE", "apollo-pharmacy")
add(6, 20, "DEBIT", 620, "APOLLO PHARMACY", "Apollo Pharmacy", None, "Health", "PURCHASE", "apollo-pharmacy")

add(4, 3, "DEBIT", 2499, "MYNTRA", "Myntra", "MYN-2025-0403", "Shopping", "PURCHASE", "myntra-purchase")
add(4, 12, "CREDIT", 2499, "MYNTRA REFUND", "Myntra", "MYN-2025-0403-R", "Shopping", "REFUND", "myntra-refund")
add(5, 18, "DEBIT", 1299, "AJIO", "Ajio", None, "Shopping", "PURCHASE", "ajio")

add(6, 21, "DEBIT", 6500, "AMAZON INDIA", "Amazon India", "AMZ-2025-0621", "Shopping", "PURCHASE", "amazon-spike")

add(4, 7, "DEBIT", 350, "CHAI POINT", "Chai Point", "HN-2025-0407-A", "Food", "PURCHASE", "chai-point-a")
add(4, 7, "DEBIT", 350, "CHAI POINT", "Chai Point", "HN-2025-0407-B", "Food", "PURCHASE", "chai-point-b")

add(3, 14, "DEBIT", 450, "ZOMATO", "Zomato", "ZOM-DUP-2025-03", "Food", "PURCHASE", "zomato-duplicate-a")
add(3, 15, "DEBIT", 450, "ZOMATO ORDER", "Zomato", "ZOM-DUP-2025-03", "Food", "PURCHASE", "zomato-duplicate-b")

add(3, 12, "DEBIT", 5000, "SELF A/C", "Self", "UPI-SELF-2025-03-D", "Transfer", "SELF_TRANSFER", "self-transfer-debit")
add(3, 12, "CREDIT", 5000, "SELF A/C", "Self", "UPI-SELF-2025-03-C", "Transfer", "SELF_TRANSFER", "self-transfer-credit")
add(5, 18, "DEBIT", 1500, "PRIYA S", "Priya S", "UPI-P2P-2025-05", "Transfer", "P2P_TRANSFER", "p2p-priya")
add(6, 2, "DEBIT", 1000, "RAHUL K", "Rahul K", "UPI-P2P-2025-06", "Transfer", "P2P_TRANSFER", "p2p-rahul")

rows.sort(key=lambda row: (row["txn_date"], row["source_message_id"]))
payload = {"profile_id": PROFILE_ID_PLACEHOLDER, "transactions": rows}
OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
print(f"wrote {len(rows)} transactions -> {OUT}")
print(f"profile_id placeholder: {PROFILE_ID_PLACEHOLDER} (replace with a newly created profile id, never 1)")
