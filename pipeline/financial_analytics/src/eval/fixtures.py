import csv
from pathlib import Path
from pipeline.financial_analytics.src.contracts import Txn

FAKE = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "fake_txns.csv"


def load_fake_txns(path=FAKE):
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            t = Txn(
                email_id=r["email_id"],
                direction=r["direction"],
                amount_paise=int(r["amount_paise"]),
                currency=r["currency"],
                txn_date=r["txn_date"],
                merchant_raw=r["merchant_raw"] or None,
                merchant_norm=r["merchant_norm"] or None,
                reference_id=r["reference_id"] or None,
                extraction_confidence=float(r["extraction_confidence"]),
                category=r["category"],
                txn_type=r["txn_type"],
            )
            t.truth_dup_group = r["truth_dup_group"] or None
            t.truth_flag = r["truth_flag"] or None
            t.truth_series = r.get("truth_series") or None
            out.append(t)
    return out
