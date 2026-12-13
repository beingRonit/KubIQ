"""Read-only preflight for independently authored synthetic E1/E2 stress data.

Bundle files follow the existing E1/E2 shapes: ``gt_emails.csv``,
``gt_transactions.csv`` and ``emails.jsonl``. ``provenance.json`` follows the
schema documented in ``docs/e1_e2_stress_protocol.md``. This command validates
and reports only; it never scores the bundle or accesses protected email bodies.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from pipeline.email_processing.src.generator.families import FAMILIES


DATA_FILES = ("gt_emails.csv", "gt_transactions.csv", "emails.jsonl")
EMAIL_COLUMNS = {"email_id", "user_id", "sender_family_id", "template_id", "is_transaction", "noise_level"}
TXN_COLUMNS = {"email_id", "user_id", "direction", "amount_paise", "currency", "txn_date",
               "merchant_norm", "txn_type", "reference_id"}
REQUIRED_FAMILY_KEYS = {"sender_family_id", "sender_domain", "contributor", "created_at",
                        "construction_method", "negative_labels_reviewed"}
LEAKY_MARKER = re.compile(r"(?i)\b(?:fam|tpl|usr|txn)_[a-z0-9_-]+\b")
KNOWN_DOMAINS = {item["domain"].lower() for item in FAMILIES.values()}


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _csv_rows(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        fields = reader.fieldnames or ()
        if len(fields) != len(set(fields)):
            raise ValueError("CSV header contains duplicate columns")
        rows = list(reader)
        if any(None in row or any(value is None for value in row.values()) for row in rows):
            raise ValueError("CSV row has a missing or extra field")
        return set(fields), rows


def _protected_split_metadata(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        reader = csv.DictReader(stream)
        required = {"email_id", "sender_family_id", "split"}
        if not required.issubset(reader.fieldnames or ()):
            raise ValueError("protected split is missing assignment metadata columns")
        rows = list(reader)
    ids = [row["email_id"] for row in rows]
    if len(ids) != len(set(ids)):
        raise ValueError("protected split contains duplicate email IDs")
    return set(ids), {row["sender_family_id"] for row in rows}


def validate_stress_bundle(bundle_dir, split_path="data/splits/e1_split_v2.csv"):
    """Validate frozen bundle shape, provenance, labels, links and family isolation."""
    root = Path(bundle_dir)
    errors, warnings = [], []
    paths = {name: root / name for name in DATA_FILES}
    manifest_path = root / "provenance.json"
    missing = [p.name for p in [*paths.values(), manifest_path] if not p.is_file()]
    if missing:
        return {"passed": False, "errors": ["missing required files: " + ", ".join(sorted(missing))],
                "warnings": [], "counts": {}}

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return {"passed": False, "errors": [f"invalid provenance.json: {type(exc).__name__}"],
                "warnings": [], "counts": {}}
    if not isinstance(manifest, dict):
        return {"passed": False, "errors": ["provenance.json must contain a JSON object"],
                "warnings": [], "counts": {}}
    if manifest.get("schema_version") != "1.0":
        errors.append("provenance schema_version must be 1.0")
    if manifest.get("frozen") is not True:
        errors.append("bundle must be marked frozen=true")
    if manifest.get("used_for_training_validation_tuning_or_model_selection") is not False:
        errors.append("contributor must attest bundle was not used for training, validation, tuning or selection")
    freeze_date = manifest.get("freeze_date", "")
    try:
        date.fromisoformat(freeze_date)
    except (TypeError, ValueError):
        errors.append("freeze_date must be an ISO YYYY-MM-DD date")
    declared_hashes = manifest.get("file_sha256", {})
    if not isinstance(declared_hashes, dict):
        errors.append("file_sha256 must be an object mapping each data file to its hash")
        declared_hashes = {}
    for name, path in paths.items():
        declared = declared_hashes.get(name)
        if not isinstance(declared, str) or not re.fullmatch(r"[0-9a-f]{64}", declared):
            errors.append(f"missing or malformed SHA-256 for {name}")
        elif _sha256(path) != declared:
            errors.append(f"SHA-256 mismatch for {name}")

    families = manifest.get("families", [])
    if not isinstance(families, list) or not 2 <= len(families) <= 3:
        errors.append("provenance must list 2 or 3 families")
        families = families if isinstance(families, list) else []
    family_meta = {}
    domains = set()
    contributors = set()
    for item in families:
        if not isinstance(item, dict) or not REQUIRED_FAMILY_KEYS.issubset(item):
            errors.append("each family needs the documented provenance fields")
            continue
        family_value, domain_value = item["sender_family_id"], item["sender_domain"]
        contributor_value = item["contributor"]
        family = family_value.strip() if isinstance(family_value, str) else ""
        domain = domain_value.strip().lower() if isinstance(domain_value, str) else ""
        contributor = contributor_value.strip().upper() if isinstance(contributor_value, str) else ""
        if not family or family in family_meta:
            errors.append("family IDs must be non-empty and unique")
        if not domain.endswith(".example"):
            errors.append(f"family {family or '<unknown>'} must use a fictional .example domain")
        if domain in KNOWN_DOMAINS:
            errors.append(f"family {family or '<unknown>'} reuses an existing sender domain")
        if domain in domains:
            errors.append("sender domains must be unique across contributed families")
        if contributor not in {"ANALYTICS", "INDEPENDENT"}:
            errors.append(f"family {family or '<unknown>'} contributor must be ANALYTICS or INDEPENDENT")
        if item.get("negative_labels_reviewed") is not True:
            errors.append(f"family {family or '<unknown>'} lacks negative-label review attestation")
        try:
            if not isinstance(item["created_at"], str):
                raise ValueError
            date.fromisoformat(item["created_at"])
        except (TypeError, ValueError):
            errors.append(f"family {family or '<unknown>'} created_at must be ISO YYYY-MM-DD")
        if not isinstance(item["construction_method"], str) or not item["construction_method"].strip():
            errors.append(f"family {family or '<unknown>'} needs a construction method")
        family_meta[family] = {"domain": domain, "contributor": contributor}
        domains.add(domain)
        contributors.add(contributor)
    if not {"ANALYTICS", "INDEPENDENT"}.issubset(contributors):
        errors.append("stress package must contain independently authored analytics and independent families")

    try:
        email_columns, labels = _csv_rows(paths["gt_emails.csv"])
        txn_columns, transactions = _csv_rows(paths["gt_transactions.csv"])
    except (OSError, UnicodeDecodeError, csv.Error, ValueError) as exc:
        return {"passed": False, "errors": [f"invalid ground-truth CSV: {type(exc).__name__}"],
                "warnings": [], "counts": {}}
    if not EMAIL_COLUMNS.issubset(email_columns):
        errors.append("gt_emails.csv is missing required E1/E2 label columns")
    if not TXN_COLUMNS.issubset(txn_columns):
        errors.append("gt_transactions.csv is missing required E2 target columns")

    label_by_id = {}
    family_counts = Counter()
    class_counts = defaultdict(Counter)
    noise_counts = Counter()
    for row in labels:
        email_id = row.get("email_id", "")
        family = row.get("sender_family_id", "")
        if not email_id or email_id in label_by_id:
            errors.append("email IDs in gt_emails.csv must be non-empty and unique")
        if row.get("is_transaction") not in {"0", "1"}:
            errors.append("is_transaction labels must be 0 or 1")
        if row.get("noise_level") not in {"clean", "moderate", "heavy"}:
            errors.append("noise_level must be clean, moderate or heavy")
        if not row.get("user_id", "").strip() or not family.strip() or not row.get("template_id", "").strip():
            errors.append("label rows require non-empty user_id, sender_family_id and template_id")
        label_by_id[email_id] = row
        family_counts[family] += 1
        class_counts[family][row.get("is_transaction", "")] += 1
        noise_counts[row.get("noise_level", "")] += 1
    if set(family_counts) != set(family_meta):
        errors.append("label family IDs do not exactly match provenance family IDs")
    for family, count in family_counts.items():
        if not 50 <= count <= 100:
            errors.append(f"family {family} has {count} emails; expected 50–100")
        if not all(class_counts[family][label] > 0 for label in ("0", "1")):
            warnings.append(f"family {family} lacks one class; record why both-class coverage was infeasible")

    txn_by_email = {}
    for row in transactions:
        email_id = row.get("email_id", "")
        if not email_id or email_id in txn_by_email:
            errors.append("transaction email IDs in gt_transactions.csv must be non-empty and unique")
        txn_by_email[email_id] = row
        if row.get("direction") not in {"CREDIT", "DEBIT"}:
            errors.append("transaction direction must be CREDIT or DEBIT")
        try:
            if not re.fullmatch(r"[0-9]+", row.get("amount_paise", "")) or int(row["amount_paise"]) <= 0:
                raise ValueError
        except (TypeError, ValueError):
            errors.append("transaction amount_paise must be a positive integer")
        if row.get("currency") != "INR":
            errors.append("transaction currency must be INR")
        try:
            parsed_date = date.fromisoformat(row.get("txn_date", ""))
            if parsed_date.isoformat() != row.get("txn_date", ""):
                raise ValueError
        except (TypeError, ValueError):
            errors.append("transaction txn_date must be ISO YYYY-MM-DD")
        if not row.get("user_id", "").strip() or not row.get("merchant_norm", "").strip() or not row.get("txn_type", "").strip():
            errors.append("transaction rows require non-empty user_id, merchant_norm and txn_type")
    expected_txn_ids = {email_id for email_id, row in label_by_id.items()
                        if row.get("is_transaction") == "1"}
    if expected_txn_ids != set(txn_by_email):
        errors.append("transaction labels and gt_transactions.csv do not link one-to-one")
    for email_id in expected_txn_ids & set(txn_by_email):
        if txn_by_email[email_id].get("user_id") != label_by_id[email_id].get("user_id"):
            errors.append("transaction and email user IDs disagree")

    message_ids = set()
    message_domains = {}
    rendered_count = 0
    try:
        rendered_lines = paths["emails.jsonl"].read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"cannot read emails.jsonl: {type(exc).__name__}")
        rendered_lines = []
    for line_number, line in enumerate(rendered_lines, 1):
        try:
            email = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"emails.jsonl line {line_number} is invalid JSON")
            continue
        if not isinstance(email, dict):
            errors.append(f"emails.jsonl line {line_number} must contain a JSON object")
            continue
        email_id = email.get("message_id")
        if not isinstance(email_id, str) or not email_id or email_id in message_ids:
            errors.append("rendered message IDs must be non-empty and unique")
            continue
        message_ids.add(email_id)
        rendered_count += 1
        label = label_by_id.get(email_id)
        if label is None:
            errors.append("rendered email has no matching ground-truth label")
            continue
        family = label.get("sender_family_id", "")
        expected_domain = family_meta.get(family, {}).get("domain")
        actual_domain = str(email.get("sender_domain", "")).lower()
        if actual_domain != expected_domain:
            errors.append("rendered sender domain does not match family provenance")
        message_domains[family] = actual_domain
        subject = str(email.get("subject", ""))
        body = str(email.get("body_text", ""))
        visible = subject + "\n" + body
        if not subject.strip() and not body.strip():
            errors.append("rendered email has empty subject and body")
        if family and re.search(r"(?i)(?<!\w)" + re.escape(family) + r"(?!\w)", visible):
            errors.append("family ID appears in rendered email text")
        template_id = str(label.get("template_id", ""))
        if template_id and re.search(r"(?i)(?<!\w)" + re.escape(template_id) + r"(?!\w)", visible):
            errors.append("template ID appears in rendered email text")
        if LEAKY_MARKER.search(visible):
            errors.append("synthetic family/template/transaction ID marker appears in rendered text")
    if message_ids != set(label_by_id):
        errors.append("rendered emails and label rows do not have exact ID coverage")

    try:
        protected_ids, split_families = _protected_split_metadata(split_path)
    except (OSError, ValueError, KeyError) as exc:
        errors.append(f"cannot read protected split family assignments: {type(exc).__name__}")
        protected_ids = set()
        split_families = set()
    overlap = split_families & set(family_meta)
    if overlap:
        errors.append("contributed family IDs overlap protected E1 split families")
    if message_ids & protected_ids:
        errors.append("contributed email IDs collide with protected split email IDs")

    return {
        "passed": not errors,
        "errors": errors,
        "warnings": warnings,
        "counts": {
            "families": len(family_meta),
            "emails_labeled": len(labels),
            "emails_rendered": rendered_count,
            "transaction_emails": len(expected_txn_ids),
            "non_transaction_emails": sum(row.get("is_transaction") == "0" for row in labels),
            "transaction_gt_rows": len(transactions),
            "noise_levels": dict(sorted(noise_counts.items())),
            "family_email_counts": dict(sorted(family_counts.items())),
            "family_class_counts": {family: dict(sorted(counts.items()))
                                    for family, counts in sorted(class_counts.items())},
        },
        "validation_only": True,
        "heldout_features_or_labels_loaded": False,
        "score_generated": False,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle_dir")
    parser.add_argument("--split", default="data/splits/e1_split_v2.csv")
    args = parser.parse_args(argv)
    result = validate_stress_bundle(args.bundle_dir, args.split)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
