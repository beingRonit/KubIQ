import csv
import hashlib
import json
import pytest

from pipeline.email_processing.src.eval.validate_stress_bundle import validate_stress_bundle


def _csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _bundle(root):
    root.mkdir()
    labels, txns, emails = [], [], []
    families = [
        {"sender_family_id": "analytics_new", "sender_domain": "analytics-new.example",
         "contributor": "ANALYTICS", "created_at": "2026-11-20",
         "construction_method": "independent fictional templates", "negative_labels_reviewed": True},
        {"sender_family_id": "independent_new", "sender_domain": "independent-new.example",
         "contributor": "INDEPENDENT", "created_at": "2026-11-21",
         "construction_method": "independent fictional templates", "negative_labels_reviewed": True},
    ]
    for family in families:
        for index in range(50):
            email_id = f"{family['sender_family_id']}-{index:03d}"
            is_txn = int(index < 25)
            labels.append({"email_id": email_id, "user_id": "stress-user",
                           "sender_family_id": family["sender_family_id"],
                           "template_id": f"template-{index % 2}",
                           "is_transaction": str(is_txn), "noise_level": "clean"})
            emails.append({"message_id": email_id, "sender_domain": family["sender_domain"],
                           "subject": "Payment confirmation" if is_txn else "Weekly information",
                           "body_text": "Rs 125 debited on 01-01-2025" if is_txn else "New offers this week"})
            if is_txn:
                txns.append({"email_id": email_id, "user_id": "stress-user", "direction": "DEBIT",
                             "amount_paise": "12500", "currency": "INR", "txn_date": "2025-01-01",
                             "merchant_norm": "SAMPLE MART", "txn_type": "PURCHASE", "reference_id": ""})
    _csv(root / "gt_emails.csv", labels)
    _csv(root / "gt_transactions.csv", txns)
    (root / "emails.jsonl").write_text(
        "\n".join(json.dumps(email) for email in emails) + "\n", encoding="utf-8")
    manifest = {"schema_version": "1.0", "frozen": True, "freeze_date": "2026-11-25",
                "used_for_training_validation_tuning_or_model_selection": False,
                "families": families,
                "file_sha256": {name: hashlib.sha256((root / name).read_bytes()).hexdigest()
                                for name in ("gt_emails.csv", "gt_transactions.csv", "emails.jsonl")}}
    (root / "provenance.json").write_text(json.dumps(manifest), encoding="utf-8")


def _split(path, family="existing", email_id="protected-id"):
    _csv(path, [{"email_id": email_id, "sender_family_id": family, "split": "train"}])


def _rehash(bundle, *names):
    manifest_path = bundle / "provenance.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for name in names:
        manifest["file_sha256"][name] = hashlib.sha256((bundle / name).read_bytes()).hexdigest()
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")


def test_stress_bundle_preflight_checks_frozen_independent_input(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is True
    assert result["counts"]["families"] == 2
    assert result["counts"]["emails_rendered"] == 100
    assert result["counts"]["transaction_emails"] == 50
    assert result["counts"]["non_transaction_emails"] == 50
    assert result["heldout_features_or_labels_loaded"] is False
    assert result["score_generated"] is False


def test_stress_bundle_preflight_rejects_hash_tamper_and_protected_family_overlap(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    (bundle / "emails.jsonl").write_text(
        (bundle / "emails.jsonl").read_text(encoding="utf-8") + " ", encoding="utf-8")
    split = tmp_path / "split.csv"
    _split(split, family="analytics_new")
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "SHA-256 mismatch for emails.jsonl" in result["errors"]
    assert "contributed family IDs overlap protected E1 split families" in result["errors"]


def test_stress_bundle_preflight_rejects_visible_template_ids(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    rendered = bundle / "emails.jsonl"
    emails = [json.loads(line) for line in rendered.read_text(encoding="utf-8").splitlines()]
    emails[0]["body_text"] += " template-0"
    rendered.write_text("\n".join(json.dumps(email) for email in emails) + "\n", encoding="utf-8")
    provenance = json.loads((bundle / "provenance.json").read_text(encoding="utf-8"))
    provenance["file_sha256"]["emails.jsonl"] = hashlib.sha256(rendered.read_bytes()).hexdigest()
    (bundle / "provenance.json").write_text(json.dumps(provenance), encoding="utf-8")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "template ID appears in rendered email text" in result["errors"]


def test_stress_bundle_preflight_rejects_non_object_manifest(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    (bundle / "provenance.json").write_text("[]", encoding="utf-8")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "provenance.json must contain a JSON object" in result["errors"]


def test_stress_bundle_preflight_rejects_duplicate_transaction_ids(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    with (bundle / "gt_transactions.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows.append(dict(rows[0]))
    _csv(bundle / "gt_transactions.csv", rows)
    _rehash(bundle, "gt_transactions.csv")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "transaction email IDs in gt_transactions.csv must be non-empty and unique" in result["errors"]


@pytest.mark.parametrize("bad_amount", ["125.5", "-125", "0"])
def test_stress_bundle_preflight_rejects_non_positive_integer_paise(tmp_path, bad_amount):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    with (bundle / "gt_transactions.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["amount_paise"] = bad_amount
    _csv(bundle / "gt_transactions.csv", rows)
    _rehash(bundle, "gt_transactions.csv")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "transaction amount_paise must be a positive integer" in result["errors"]


def test_stress_bundle_preflight_rejects_incomplete_transaction_label(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    with (bundle / "gt_emails.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows[0]["template_id"] = ""
    _csv(bundle / "gt_emails.csv", rows)
    _rehash(bundle, "gt_emails.csv")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "label rows require non-empty user_id, sender_family_id and template_id" in result["errors"]


def test_stress_bundle_preflight_rejects_duplicate_label_ids(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    with (bundle / "gt_emails.csv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    rows.append(dict(rows[0]))
    _csv(bundle / "gt_emails.csv", rows)
    _rehash(bundle, "gt_emails.csv")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "email IDs in gt_emails.csv must be non-empty and unique" in result["errors"]


def test_stress_bundle_preflight_rejects_short_csv_rows(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    labels = bundle / "gt_emails.csv"
    lines = labels.read_text(encoding="utf-8").splitlines()
    lines[1] = ",".join(lines[1].split(",")[:-1])
    labels.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _rehash(bundle, "gt_emails.csv")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "invalid ground-truth CSV: ValueError" in result["errors"]


def test_stress_bundle_preflight_rejects_non_object_rendered_json(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    rendered = bundle / "emails.jsonl"
    lines = rendered.read_text(encoding="utf-8").splitlines()
    lines[0] = "[]"
    rendered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _rehash(bundle, "emails.jsonl")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "emails.jsonl line 1 must contain a JSON object" in result["errors"]


def test_stress_bundle_preflight_rejects_duplicate_rendered_ids(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    rendered = bundle / "emails.jsonl"
    lines = rendered.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[0]
    rendered.write_text("\n".join(lines) + "\n", encoding="utf-8")
    _rehash(bundle, "emails.jsonl")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "rendered message IDs must be non-empty and unique" in result["errors"]


def test_stress_bundle_preflight_requires_both_contributor_roles(tmp_path):
    bundle = tmp_path / "bundle"
    _bundle(bundle)
    manifest_path = bundle / "provenance.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["families"][1]["contributor"] = "ANALYTICS"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    split = tmp_path / "split.csv"
    _split(split)
    result = validate_stress_bundle(bundle, split)
    assert result["passed"] is False
    assert "stress package must contain independently authored analytics and independent families" in result["errors"]
