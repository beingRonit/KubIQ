"""Generator PII shapes are templated; this does not prove real-bank-email quality."""
import csv
import hashlib
import json
import re
import time
import warnings

from pipeline.email_processing.src.generator.make_dataset import main
from pipeline.email_processing.src.redact.redact import redact_text, _OTP_SKIP
from pipeline.email_processing.src.redact.residual import scan
from pipeline.email_processing.src.generator.templates import fmt_date, fmt_inr
from datetime import date


def _run(path):
    main(["--seed", "42", "--users", "2", "--months", "6", "--out", str(path)])
    labels = {r["email_id"]: r for r in csv.DictReader(open(path / "gt_emails.csv", encoding="utf-8"))}
    txns = list(csv.DictReader(open(path / "gt_transactions.csv", encoding="utf-8")))
    emails = {r["message_id"]: r for r in map(json.loads, open(path / "emails.jsonl", encoding="utf-8"))}
    output=[]; samples=[]; redacted_by_id={}; skipped_otp=0
    started=time.monotonic()
    for i, email in enumerate(emails.values()):
        if _OTP_SKIP.search(email["subject"] + "\n" + email["body_text"]):
            skipped_otp += 1
            continue
        raw=email["body_text"] + ("\nDear Aman Verma, contact fake.user@example.com PAN ABCDE1234F phone 9876543210." if i % 5 == 0 else "")
        redacted, _=redact_text(raw, known_names={"Aman Verma", "Aman"})
        assert not any(x.severity=="HIGH" for x in scan(redacted)), email["message_id"]
        if i % 5 == 0:
            assert all(value not in redacted for value in ("fake.user@example.com", "ABCDE1234F", "9876543210", "Aman Verma")), email["message_id"]
        assert redact_text(redacted, known_names={"Aman Verma", "Aman"})[0] == redacted
        redacted_by_id[email["message_id"]]=redacted
        output.append({"email_id": email["message_id"], "body_text": redacted})
        samples.append((raw, email))
    assert skipped_otp > 0
    for txn in txns:
        label=labels[txn["email_id"]]
        email=emails[txn["email_id"]]
        redacted=redacted_by_id[txn["email_id"]]
        assert email["body_text"] or label["is_transaction"] == "1"
        normalized_body=re.sub(r"\s+", " ", redacted).strip()
        expected_amounts=[re.sub(r"\s+", " ", fmt_inr(int(txn["amount_paise"]), n)).strip() for n in range(4)]
        expected_dates=[re.sub(r"\s+", " ", fmt_date(date.fromisoformat(txn["txn_date"]), n)).strip() for n in range(4)]
        assert any(value in normalized_body for value in expected_amounts), txn["email_id"]
        assert any(value in normalized_body for value in expected_dates), txn["email_id"]
    # Performance smoke is intentionally a warning, not a privacy acceptance waiver.
    for i in range(5000):
        raw, txn=samples[i % len(samples)]
        redact_text(raw, known_names={"Aman Verma", "Aman"})
    elapsed=time.monotonic()-started
    print(f"Synthetic 5,000-email redaction: {elapsed:.2f}s")
    return output, elapsed


def test_redaction_integration_preserves_gt_and_is_deterministic(tmp_path):
    a, ta = _run(tmp_path / "a")
    b, tb = _run(tmp_path / "b")
    ba=json.dumps(a,sort_keys=True).encode();bb=json.dumps(b,sort_keys=True).encode()
    assert hashlib.sha256(ba).digest()==hashlib.sha256(bb).digest()
    if ta >= 30 or tb >= 30:
        warnings.warn(f"Synthetic 5,000-email redaction performance exceeded 30s: {ta:.2f}s / {tb:.2f}s")
