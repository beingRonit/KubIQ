from __future__ import annotations

import hashlib
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.app.schemas import SampleImport
from pipeline.financial_analytics.src.pipeline_analytics import run_m2
from pipeline.shared.contracts import Txn

PAYLOAD_PATH = Path(__file__).with_name("sample_import_payload.json")
EXPECTED_START = "2025-01-01"
EXPECTED_END = "2025-06-30"

errors: list[str] = []


def check(condition: bool, message: str) -> None:
    if not condition:
        errors.append(message)


raw_bytes = PAYLOAD_PATH.read_bytes()
raw = json.loads(raw_bytes)
payload = SampleImport.model_validate(raw)
transactions = payload.transactions

check(payload.profile_id != 1, "profile_id must not be 1 (Personal profile)")
check(payload.profile_id > 0, "profile_id must be positive")
check(not payload.emails, "payload must contain transactions only")
check(len(transactions) >= 60, "expected at least 60 transactions")
check(len(transactions) <= 10000, "transaction count exceeds API limit")

source_ids = [txn.source_message_id for txn in transactions]
check(len(source_ids) == len(set(source_ids)), "source_message_id values must be unique")
check(all(txn.currency == "INR" for txn in transactions), "all transactions must be INR")
check(all(txn.amount_paise >= 0 for txn in transactions), "amount_paise must be non-negative")
check(all(EXPECTED_START <= txn.txn_date <= EXPECTED_END for txn in transactions), "dates must be within 2025-01-01..2025-06-30")
check([txn.txn_date for txn in transactions] == sorted(txn.txn_date for txn in transactions), "transactions should be date-sorted")

direction_counts = Counter(txn.direction for txn in transactions)
category_counts = Counter(txn.category for txn in transactions)
type_counts = Counter(txn.txn_type for txn in transactions)
merchant_counts = Counter(txn.merchant_norm for txn in transactions)
reference_counts = Counter(txn.reference_id for txn in transactions if txn.reference_id)

check(direction_counts["CREDIT"] >= 7, "expected salary/refund/transfer credits")
check(type_counts["SALARY"] == 6, "expected six monthly salaries")
check(type_counts["OTHER_INCOME"] == 6, "expected six monthly freelance credits")
check("Tata Power" not in merchant_counts, "Tata Power must not appear in the replacement dataset")
check(merchant_counts["Adani Electricity"] == 6, "expected six electricity bills")
check(merchant_counts["ACT Fibernet"] == 6, "expected six broadband bills")
check(merchant_counts["Netflix"] == 6, "expected six Netflix charges")
check(merchant_counts["Amazon Prime Video"] == 6, "expected six Prime Video charges")
check(merchant_counts["JioHotstar"] == 6, "expected six JioHotstar charges")
check(merchant_counts["YouTube Premium"] == 6, "expected six YouTube Premium charges")
check(merchant_counts["Spotify India"] == 6, "expected six Spotify charges")
check(merchant_counts["BigBasket"] >= 5, "expected monthly grocery purchases")

for month in range(1, 7):
    monthly_income = sum(
        txn.amount_paise
        for txn in transactions
        if txn.direction == "CREDIT"
        and txn.txn_type in {"SALARY", "OTHER_INCOME"}
        and txn.txn_date.startswith(f"2025-{month:02d}")
    )
    check(monthly_income == 7500000, f"2025-{month:02d} income must be 75,000 across sources")
check(reference_counts["ZOM-DUP-2025-03"] == 2, "expected one intentional duplicate pair")
check("HN-2025-0407-A" in reference_counts and "HN-2025-0407-B" in reference_counts, "expected hard-negative pair")
check(any(txn.txn_type == "REFUND" and txn.direction == "CREDIT" for txn in transactions), "expected refund credit")
check(any(txn.txn_type == "SELF_TRANSFER" for txn in transactions), "expected self-transfer")
check(any(txn.txn_type == "P2P_TRANSFER" for txn in transactions), "expected P2P transfer")

bills = sorted(
    (txn for txn in transactions if txn.merchant_norm == "Adani Electricity" and txn.txn_type == "BILL"),
    key=lambda txn: (txn.txn_date, txn.source_message_id),
)
if len(bills) >= 4:
    prior = bills[-4:-1]
    base = median(txn.amount_paise for txn in prior)
    last = bills[-1]
    previous = bills[-2]
    check(last.amount_paise > base * 1.25, "final electricity bill must exceed prior median by 25%")
    check(last.amount_paise > previous.amount_paise * 1.25, "final electricity bill must jump 25% over prior bill")
    check(last.source_message_id == "synth-2025-06-adani-power", "final electricity bill source id changed")

analytics_txns = []
for index, txn in enumerate(transactions, start=1):
    item = Txn(
        email_id=txn.source_message_id,
        direction=txn.direction,
        amount_paise=txn.amount_paise,
        currency=txn.currency,
        txn_date=txn.txn_date,
        merchant_raw=txn.merchant_raw,
        merchant_norm=txn.merchant_norm,
        reference_id=txn.reference_id,
        extraction_confidence=0.95,
        snippet=None,
        category=txn.category,
        txn_type=txn.txn_type,
        category_confidence=0.95,
    )
    item.profile_id = payload.profile_id
    item.transaction_id = index
    item.user_corrected = False
    item.preserve_category = True
    item.source_kind = None
    analytics_txns.append(item)

analytics = run_analytics(analytics_txns, horizon=3, allow_cross_source_fallback=False)
series = {item.merchant_norm: item for item in analytics["series"]}
anomalies = analytics["anomalies"]
insights = analytics["insights"]

check("Adani Electricity" in series, "Analytics dry run must detect Adani Electricity recurring series")
if "Adani Electricity" in series:
    check(series["Adani Electricity"].period == "MONTHLY", "electricity series must be monthly")
    check(series["Adani Electricity"].status == "ACTIVE", "electricity series must be active")
check("ACT Fibernet" in series, "Analytics dry run must detect ACT Fibernet recurring series")
check(any(a.kind == "BILL_INCREASE" and a.email_id == "synth-2025-06-adani-power" for a in anomalies), "Analytics dry run must flag June electricity bill increase")
check(any(a.kind == "AMOUNT_SPIKE" and a.email_id == "synth-2025-06-amazon-spike" for a in anomalies), "Analytics dry run must flag Amazon shopping spike")
check(any(i.kind == "BILL_INCREASE" for i in insights), "Analytics dry run must generate bill-increase insight")

print(f"payload: {PAYLOAD_PATH}")
print(f"sha256: {hashlib.sha256(raw_bytes).hexdigest()}")
print(f"profile_id placeholder: {payload.profile_id}")
print(f"transactions: {len(transactions)}")
print(f"date range: {transactions[0].txn_date}..{transactions[-1].txn_date}")
print(f"directions: {dict(sorted(direction_counts.items()))}")
print(f"types: {dict(sorted(type_counts.items()))}")
print(f"categories: {dict(sorted(category_counts.items()))}")
print(f"Analytics series: {len(series)}")
print(f"Analytics anomalies: {sorted((a.email_id, a.kind) for a in anomalies)}")
print(f"Analytics insights: {sorted(i.kind for i in insights)}")
print(f"Analytics forecasts: {len(analytics['forecast'])}")

if errors:
    print("validation: FAILED")
    for error in errors:
        print(f"- {error}")
    raise SystemExit(1)

print("validation: OK (schema, coverage, duplicate/refund/transfer cases, Analytics dry run)")
print("database: untouched (no connection or import call)")
