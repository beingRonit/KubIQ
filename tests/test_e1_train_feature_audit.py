import csv
import json

from pipeline.email_processing.src.eval import audit_e1_train_features as audit
from pipeline.email_processing.src.models import e1_v2


def _write_rows(path, rows):
    with path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def test_train_only_feature_audit_never_requests_validation_or_test(tmp_path, monkeypatch):
    dataset = tmp_path / "dataset"
    dataset.mkdir()
    rows = []
    split_rows = []
    emails = []
    samples = [
        ("train-1", "train-family", "1", "Payment completed Rs 100 debited reference ABC12345"),
        ("train-2", "train-family", "1", "Payment completed Rs 200 debited reference DEF12345"),
        ("train-3", "train-family", "0", "Weekly offer save 20 percent shop today"),
        ("train-4", "train-family", "0", "Weekly offer save 30 percent shop today"),
        ("validation-1", "validation-family", "0", "VALIDATION_SECRET offer"),
        ("test-1", "test-family", "1", "TEST_SECRET payment"),
    ]
    for email_id, family, label, body in samples:
        rows.append({"email_id": email_id, "sender_family_id": family,
                     "is_transaction": label})
        split_rows.append({"email_id": email_id, "sender_family_id": family,
                           "split": {"train-family": "train", "validation-family": "validation",
                                     "test-family": "test"}[family]})
        emails.append({"message_id": email_id, "subject": "Synthetic message",
                       "body_text": body})
    _write_rows(dataset / "gt_emails.csv", rows)
    split_path = tmp_path / "split.csv"
    _write_rows(split_path, split_rows)
    (dataset / "emails.jsonl").write_text(
        "\n".join(json.dumps(row) for row in emails) + "\n", encoding="utf-8")
    validation_path = tmp_path / "frozen_validation.json"
    validation_path.write_text(json.dumps({
        "config_frozen": True,
        "split_sha256": __import__("hashlib").sha256(split_path.read_bytes()).hexdigest(),
        "dataset_version": "synthetic-fixture",
        "families": {"train": 1, "validation": 1, "test": 1},
        "tfidf_leakage_audit": {
            "top25_positive": [{"feature": "saved_train_positive", "weight": 1.0}],
            "top25_negative": [{"feature": "saved_train_negative", "weight": -1.0}],
            "review": [],
        },
    }), encoding="utf-8")

    requested_splits = []
    requested_bodies = []
    original_labels, original_bodies = e1_v2._label_rows, e1_v2._load_bodies

    def train_labels_only(*args, **kwargs):
        requested_splits.append(args[2])
        assert args[2] == {"train"}
        return original_labels(*args, **kwargs)

    def train_bodies_only(*args, **kwargs):
        requested_bodies.append(set(args[1]))
        assert set(args[1]) == {"train-1", "train-2", "train-3", "train-4"}
        return original_bodies(*args, **kwargs)

    monkeypatch.setattr(e1_v2, "_label_rows", train_labels_only)
    monkeypatch.setattr(e1_v2, "_load_bodies", train_bodies_only)

    first = audit.audit_train_only(str(dataset), str(split_path), str(validation_path),
                                   str(tmp_path / "audit-a.json"))
    second = audit.audit_train_only(str(dataset), str(split_path), str(validation_path),
                                    str(tmp_path / "audit-b.json"))
    assert first == second
    assert requested_splits == [{"train"}, {"train"}]
    assert all("validation-1" not in ids and "test-1" not in ids for ids in requested_bodies)
    assert set(first["models"]) == {"MultinomialNB", "LogisticRegression", "LinearSVC"}
    assert first["models"]["LinearSVC"]["top25_positive"][0]["feature"] == "saved_train_positive"
    serialized = json.dumps(first)
    assert "VALIDATION_SECRET" not in serialized and "TEST_SECRET" not in serialized
    assert first["validation_or_test_loaded"] is False
    assert first["diagnostic_models_saved"] is False


def test_train_feature_audit_flags_known_synthetic_brand_features():
    assert audit._sender_brand_matches(["payment northstar bank", "generic debit"]) == ["Northstar Bank"]
