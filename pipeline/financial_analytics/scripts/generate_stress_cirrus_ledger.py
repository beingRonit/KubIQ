"""Generate and validate the deterministic financial analytics Cirrus Ledger stress contribution."""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.util
import json
import random
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path


SCRIPT_VERSION = "1.0.0"
FAMILY_ID = "cirrus_ledger_family"
DOMAIN = "notices.cirrusledger.example"
BRAND = "Cirrus Ledger"
EMAIL_COLUMNS = ["email_id", "user_id", "sender_family_id", "template_id", "is_transaction", "noise_level"]
TXN_COLUMNS = ["email_id", "user_id", "direction", "amount_paise", "currency", "txn_date", "merchant_norm", "txn_type", "reference_id"]
ZIP_FILES = ("gt_emails.csv", "gt_transactions.csv", "emails.jsonl", "provenance.json")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _money(rng: random.Random, index: int) -> tuple[int, str]:
    choices = [
        (125050, "₹1,250.50"), (2500000, "INR 25,000.00"), (87500, "Rs. 875.00"),
        (12500000, "₹1,25,000.00"), (499900, "Rs 4,999.00"), (310075, "INR 3,100.75"),
        (65000, "₹650"), (1850000, "Rs. 18,500.00"), (29900, "INR 299.00"),
        (720000, "₹7,200.00"), (5500000, "Rs 55,000.00"), (149500, "INR 1,495.00"),
    ]
    amount, rendered = choices[index % len(choices)]
    if index % 5 == 0:
        rendered = f"INR {amount // 100:,}.{amount % 100:02d}"
    elif index % 7 == 0:
        rupees, paise = divmod(amount, 100)
        rendered = f"Rs {rupees}.{paise:02d} debited"
    return amount, rendered


def _transaction(index: int, rng: random.Random) -> tuple[dict, dict, dict]:
    email_id = f"CIRRUS-E{index + 1:03d}"
    user_id = f"CIRRUS-U{(index % 6) + 1:02d}"
    merchants = ["NORTHSTAR GROCER", "METROLINE TRANSIT", "CEDAR PHARMACY", "LANTERN CAFE", "HARBOR BOOKS"]
    txn_type = ("OTHER_INCOME", "REFUND", "BILL", "SUBSCRIPTION", "PURCHASE")[index % 5]
    direction = "CREDIT" if txn_type in {"OTHER_INCOME", "REFUND"} else "DEBIT"
    merchant = {
        "OTHER_INCOME": "CIRRUS REWARDS",
        "REFUND": "PAPERBIRD MARKET",
        "BILL": "TIDEWAY UTILITIES",
        "SUBSCRIPTION": "ORBITAL CLOUD",
        "PURCHASE": merchants[(index // 5) % len(merchants)],
    }[txn_type]
    amount, rendered_amount = _money(rng, index)
    ordinal = index % 28 + 1
    month = index % 12 + 1
    year = 2025 + index // 36
    txn_date = date(year, month, min(ordinal, 28))
    date_styles = [
        txn_date.isoformat(), txn_date.strftime("%d/%m/%Y"),
        txn_date.strftime("%d %b %Y"), txn_date.strftime("%B %d, %Y"),
    ]
    date_text = date_styles[index % len(date_styles)]
    reference = f"CL{rng.randrange(10000000, 99999999)}" if index % 4 else ""
    template = ["debit_card_notice", "upi_transfer_notice", "merchant_settlement", "credit_posted", "bill_payment_receipt"][index % 5]
    if txn_type == "OTHER_INCOME":
        subject = f"Reward credit posted | {txn_date.strftime('%b %Y')}"
        body = f"{BRAND} account update: INR {amount // 100:,}.{amount % 100:02d} reward credit was received from {merchant} on {date_text}. Reference {reference or 'not provided'}."
        template = "reward_credit_notice"
    elif txn_type == "REFUND":
        subject = "Purchase refund completed"
        body = f"A refund of {rendered_amount} has been credited for {merchant}, dated {date_text}. Ref: {reference or 'not provided'}."
        template = "refund_confirmation"
    elif txn_type == "BILL":
        subject = "Utility bill payment receipt"
        body = f"Your TIDEWAY UTILITIES bill payment of {rendered_amount} was paid on {date_text}. Confirmation reference: {reference or 'unavailable'}."
        template = "utility_bill_paid"
    elif txn_type == "SUBSCRIPTION":
        subject = "Monthly service charge completed"
        body = f"The ORBITAL CLOUD subscription charge of {rendered_amount} was debited on {date_text}. Reference: {reference or 'unavailable'}."
        template = "subscription_charge"
    elif index % 3 == 0:
        subject = f"Card purchase alert — {merchant.title()}"
        body = f"{BRAND} card ending 4821: {rendered_amount} was charged at {merchant.title()} on {date_text}. Reference ID: {reference or 'unavailable'}."
    elif index % 3 == 1:
        subject = "Payment completed"
        body = f"Payment sent to {merchant.title()}\nAmount: {rendered_amount}\nDate: {date_text}\nTransaction reference: {reference or 'unavailable'}"
    else:
        subject = f"Your {merchant.title()} payment receipt"
        body = f"We received your payment of {rendered_amount} for {merchant.title()} on {date_text}. Confirmation code {reference or 'unavailable'}."
    label = {"email_id": email_id, "user_id": user_id, "sender_family_id": FAMILY_ID,
             "template_id": template, "is_transaction": "1",
             "noise_level": ("clean", "moderate", "heavy")[index % 3]}
    txn = {"email_id": email_id, "user_id": user_id, "direction": direction,
           "amount_paise": str(amount), "currency": "INR", "txn_date": txn_date.isoformat(),
           "merchant_norm": merchant, "txn_type": txn_type, "reference_id": reference}
    rendered = {"message_id": email_id, "sender_domain": DOMAIN, "subject": subject, "body_text": body}
    return label, txn, rendered


def _non_transaction(index: int) -> tuple[dict, dict]:
    email_id = f"CIRRUS-E{index + 1:03d}"
    user_id = f"CIRRUS-U{(index % 6) + 1:02d}"
    cases = [
        ("monthly_statement", "Your monthly activity summary", "Your Cirrus Ledger statement is ready. It summarizes activity through 31 May 2025; no funds moved in this notice."),
        ("bill_reminder", "Reminder: utility payment due soon", "A bill of INR 1,250.00 is due on 14 June 2025. This is a reminder only; no amount has been debited."),
        ("failed_payment", "Payment could not be completed", "Your attempted payment of ₹4,999.00 was declined on 12 July 2025. Nothing was charged to your account."),
        ("promotion", "Weekend offers from Cirrus partners", "Save 15% at selected merchants this weekend. Prices start at Rs. 299.00; this message is an offer, not a receipt."),
        ("security_notice", "Sign-in verification requested", "A verification code was requested for your account. Do not share it. This notice does not confirm a payment."),
        ("payment_pending", "Payment is still processing", "Your payment request for INR 3,100.75 remains pending. We will send a receipt only if the payment completes."),
    ]
    template, subject, body = cases[index % len(cases)]
    label = {"email_id": email_id, "user_id": user_id, "sender_family_id": FAMILY_ID,
             "template_id": template, "is_transaction": "0",
             "noise_level": ("clean", "moderate", "heavy")[index % 3]}
    rendered = {"message_id": email_id, "sender_domain": DOMAIN, "subject": subject, "body_text": body}
    return label, rendered


def generate(out_dir: Path, seed: int, generated_at: str) -> dict:
    rng = random.Random(seed)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty output directory: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    labels, transactions, rendered = [], [], []
    for index in range(72):
        if index < 48:
            label, txn, email = _transaction(index, rng)
            transactions.append(txn)
        else:
            label, email = _non_transaction(index)
        labels.append(label)
        rendered.append(email)
    _write_csv(out_dir / "gt_emails.csv", EMAIL_COLUMNS, labels)
    _write_csv(out_dir / "gt_transactions.csv", TXN_COLUMNS, transactions)
    (out_dir / "emails.jsonl").write_text(
        "".join(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n" for item in rendered),
        encoding="utf-8",
        newline="",
    )
    counts = Counter(row["is_transaction"] for row in labels)
    manifest = {
        "bundle_name": "cirrus_ledger_v1",
        "bundle_version": "1.0.0",
        "schema_version": "1.0",
        "ownership": "FINANCIAL_ANALYTICS",
        "contributor_role": "FINANCIAL_ANALYTICS",
        "authoring": "Financial-analytics-directed synthetic data design; no human manual authorship is claimed",
        "generation_method": "Deterministic Python script",
        "generator_script_version": SCRIPT_VERSION,
        "generated_at_utc": generated_at,
        "seed": seed,
        "email_count": len(rendered),
        "gt_email_count": len(labels),
        "gt_transaction_count": len(transactions),
        "class_counts": {"transaction": counts["1"], "non_transaction": counts["0"]},
        "sender_family": {"sender_family_id": FAMILY_ID, "sender_domain": DOMAIN,
                          "description": "Cirrus Ledger fictional account-notice and payment-receipt sender family"},
        "contract_version": "KubIQ shared contract (pipeline/shared/contracts.py); stress CSV protocol schema 1.0",
        "synthetic_only": True,
        "used_for_training_validation_tuning_or_model_selection": False,
        "frozen": True,
        "freeze_date": generated_at[:10],
        "families": [{"sender_family_id": FAMILY_ID, "sender_domain": DOMAIN, "contributor": "ANALYTICS",
                       "created_at": generated_at[:10],
                       "construction_method": "Financial-analytics-directed deterministic script; seed recorded in this manifest",
                       "negative_labels_reviewed": True,
                       "negative_label_review_method": "Deterministic content-rule validation; no independent human review is claimed."}],
        "scenarios": ["debit card purchase", "completed payment", "utility bill payment", "subscription charge",
                      "refund credited", "other income credit", "localized currency and lakh formatting",
                      "multiple date renderings", "optional references", "bill reminder", "failed payment",
                      "pending payment", "promotion", "statement", "security notice"],
        "dedup_scenarios": {"included": False,
                            "reason": "Protocol transaction GT has no dedup-group field; one transaction email per unique transaction is used."},
        "file_sha256": {name: sha256(out_dir / name) for name in ZIP_FILES[:3]},
    }
    (out_dir / "provenance.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    _validate_contribution(out_dir)
    return manifest


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def _validate_contribution(root: Path) -> dict:
    expected_files = set(ZIP_FILES)
    if {path.name for path in root.iterdir() if path.is_file()} != expected_files:
        raise ValueError("contribution directory must contain exactly the four documented files")
    email_cols, labels = _read_csv(root / "gt_emails.csv")
    txn_cols, txns = _read_csv(root / "gt_transactions.csv")
    if email_cols != EMAIL_COLUMNS or txn_cols != TXN_COLUMNS:
        raise ValueError("CSV headers do not exactly match stress protocol")
    if not 50 <= len(labels) <= 100 or len({row["email_id"] for row in labels}) != len(labels):
        raise ValueError("expected 50-100 uniquely labeled emails")
    if len({row["email_id"] for row in txns}) != len(txns):
        raise ValueError("duplicate transaction email IDs")
    if Counter(row["is_transaction"] for row in labels) != Counter({"1": 48, "0": 24}):
        raise ValueError("class counts differ from intended 48 transaction / 24 non-transaction design")
    by_id = {row["email_id"]: row for row in labels}
    txn_by_id = {row["email_id"]: row for row in txns}
    if {key for key, row in by_id.items() if row["is_transaction"] == "1"} != set(txn_by_id):
        raise ValueError("transaction label/GT links are not one-to-one")
    for email_id, txn in txn_by_id.items():
        if txn["user_id"] != by_id[email_id]["user_id"] or txn["direction"] not in {"CREDIT", "DEBIT"}:
            raise ValueError("transaction links or direction are inconsistent")
        if not txn["amount_paise"].isdigit() or int(txn["amount_paise"]) <= 0 or txn["currency"] != "INR":
            raise ValueError("invalid amount/currency")
        if date.fromisoformat(txn["txn_date"]).isoformat() != txn["txn_date"]:
            raise ValueError("invalid ISO transaction date")
        if txn["txn_type"] not in {"SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION", "EMI", "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER"}:
            raise ValueError("unsupported transaction type")
        if txn["direction"] == "CREDIT" and txn["txn_type"] not in {"OTHER_INCOME", "REFUND", "SALARY"}:
            raise ValueError("credit direction/type mismatch")
        if txn["direction"] == "DEBIT" and txn["txn_type"] in {"OTHER_INCOME", "REFUND", "SALARY"}:
            raise ValueError("debit direction/type mismatch")
        if txn["txn_type"] == "BILL" and txn["merchant_norm"] != "TIDEWAY UTILITIES":
            raise ValueError("bill example merchant/type mismatch")
        if txn["txn_type"] == "SUBSCRIPTION" and txn["merchant_norm"] != "ORBITAL CLOUD":
            raise ValueError("subscription example merchant/type mismatch")
    rendered = [json.loads(line) for line in (root / "emails.jsonl").read_text(encoding="utf-8").splitlines()]
    rendered_by_id = {row["message_id"]: row for row in rendered}
    if len(rendered_by_id) != len(rendered) or set(rendered_by_id) != set(by_id):
        raise ValueError("rendered IDs are duplicated or do not match labels")
    for email_id, email in rendered_by_id.items():
        if email["sender_domain"] != DOMAIN or not (email["subject"].strip() or email["body_text"].strip()):
            raise ValueError("sender domain or email content invalid")
        if by_id[email_id]["sender_family_id"] != FAMILY_ID:
            raise ValueError("family label mismatch")
        if by_id[email_id]["is_transaction"] == "1":
            txn = txn_by_id[email_id]
            body = email["subject"] + " " + email["body_text"]
            rupees, paise = divmod(int(txn["amount_paise"]), 100)
            indian_rupees = (str(rupees) if rupees < 1000 else
                             f"{str(rupees % 1000).zfill(3)}" if rupees < 100000 else
                             f"{str(rupees // 100000)},{str((rupees // 1000) % 100).zfill(2)},{str(rupees % 1000).zfill(3)}")
            if rupees >= 1000 and rupees < 100000:
                indian_rupees = f"{rupees // 1000},{str(rupees % 1000).zfill(3)}"
            amount_forms = {f"{rupees:,}", str(rupees), indian_rupees}
            if not any(token in body for token in amount_forms):
                raise ValueError(f"amount not visibly represented for {email_id}")
            if txn["txn_date"] not in body and date.fromisoformat(txn["txn_date"]).strftime("%d/%m/%Y") not in body:
                try:
                    parsed_date = date.fromisoformat(txn["txn_date"])
                    date_tokens = (parsed_date.strftime("%d %b %Y"), parsed_date.strftime("%B %d, %Y"))
                    if not any(value in body for value in date_tokens):
                        raise ValueError(f"date not visibly represented for {email_id}")
                except ValueError as exc:
                    raise ValueError(f"date not visibly represented for {email_id}") from exc
            if txn["merchant_norm"] not in body.upper() and txn["merchant_norm"] != "CIRRUS REWARDS":
                raise ValueError(f"merchant not visibly represented for {email_id}")
            semantic_cues = {
                "OTHER_INCOME": ("reward credit", "was received"),
                "REFUND": ("refund", "credited"),
                "BILL": ("bill payment", "was paid"),
                "SUBSCRIPTION": ("subscription charge", "was debited"),
                "PURCHASE": ("charged", "payment sent", "payment of"),
            }
            if not any(cue in body.lower() for cue in semantic_cues[txn["txn_type"]]):
                raise ValueError(f"body does not support transaction type for {email_id}")
        else:
            body_lower = (email["subject"] + " " + email["body_text"]).lower()
            if not any(word in body_lower for word in ("reminder", "declined", "offer", "verification", "pending", "statement")):
                raise ValueError(f"non-transaction wording is not supported for {email_id}")

    repo_root = Path(__file__).resolve().parents[3]
    split_path = repo_root / "data" / "splits" / "e1_split_v2.csv"
    with split_path.open(encoding="utf-8", newline="") as stream:
        protected = list(csv.DictReader(stream))
    protected_ids = {row["email_id"] for row in protected}
    protected_families = {row["sender_family_id"] for row in protected}
    if set(by_id) & protected_ids or FAMILY_ID in protected_families:
        raise ValueError("contribution ID or family collides with protected E1 split")

    frozen_gt_path = repo_root / "data" / "email_processing" / "synthetic" / "stage5_v010_50_final" / "gt_emails.csv"
    with frozen_gt_path.open(encoding="utf-8-sig", newline="") as stream:
        frozen_rows = list(csv.DictReader(stream))
    frozen_ids = {row["email_id"] for row in frozen_rows}
    frozen_families = {row["sender_family_id"] for row in frozen_rows}
    if set(by_id) & frozen_ids or FAMILY_ID in frozen_families:
        raise ValueError("contribution ID or family collides with frozen email processing GT")

    email_family_path = repo_root / "pipeline" / "email_processing" / "src" / "generator" / "families.py"
    spec = importlib.util.spec_from_file_location("kubiq_email_families_for_stress_check", email_family_path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load email processing family registry for isolation check")
    email_families = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(email_families)
    if any(item["domain"].lower() == DOMAIN for item in email_families.FAMILIES.values()):
        raise ValueError("contribution domain collides with an email processing sender family")
    manifest = json.loads((root / "provenance.json").read_text(encoding="utf-8"))
    for name, declared in manifest["file_sha256"].items():
        if sha256(root / name) != declared:
            raise ValueError(f"SHA-256 mismatch: {name}")
    return {"email_count": len(labels), "transaction_count": len(txns),
            "non_transaction_count": len(labels) - len(txns), "families": 1,
            "unique_email_ids": len(by_id), "unique_transaction_ids": len(txn_by_id),
            "protected_split_id_collisions": 0, "protected_split_family_collisions": 0,
            "frozen_gt_id_collisions": 0, "frozen_gt_family_collisions": 0,
            "email_sender_domain_collisions": 0}


def package(root: Path, zip_path: Path, generated_at: str) -> None:
    stamp = datetime.fromisoformat(generated_at.replace("Z", "+00:00")).astimezone(timezone.utc)
    zip_time = (stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in ZIP_FILES:
            info = zipfile.ZipInfo(name, date_time=zip_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (root / name).read_bytes())
    with zipfile.ZipFile(zip_path) as archive:
        if sorted(archive.namelist()) != sorted(ZIP_FILES):
            raise ValueError("ZIP does not contain exactly the four required files")
        for name in ZIP_FILES:
            if archive.read(name) != (root / name).read_bytes():
                raise ValueError(f"ZIP member differs from source: {name}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--generated-at", required=True, help="Actual generation time in ISO UTC format; reused for deterministic reruns")
    parser.add_argument("--zip", type=Path)
    args = parser.parse_args(argv)
    stamp = datetime.fromisoformat(args.generated_at.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        parser.error("--generated-at must include a timezone")
    generated_at = stamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    manifest = generate(args.out, args.seed, generated_at)
    result = _validate_contribution(args.out)
    bundle_hashes = {name: sha256(args.out / name) for name in ZIP_FILES}
    print(json.dumps({"passed": True, **result, "family_id": FAMILY_ID,
                      "file_sha256": bundle_hashes}, indent=2))
    if args.zip:
        package(args.out, args.zip, generated_at)
        print(json.dumps({"zip": str(args.zip), "sha256": sha256(args.zip), "members": list(ZIP_FILES)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
