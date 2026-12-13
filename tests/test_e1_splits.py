import csv
import json

import pytest

from pipeline.email_processing.src.eval.make_splits import (
    build_family_assignment,
    validate_family_assignment,
    write_split,
)


def _rows():
    rows = []
    # Five families with both labels are necessary to give every split
    # independent negative-bearing family evidence in this fixture.
    for family in range(5):
        rows.extend([
            {"email_id": f"e{family}-n", "sender_family_id": f"f{family}", "is_transaction": "0"},
            {"email_id": f"e{family}-p", "sender_family_id": f"f{family}", "is_transaction": "1"},
        ])
    for family in range(5, 10):
        rows.append({"email_id": f"e{family}-p", "sender_family_id": f"f{family}", "is_transaction": "1"})
    return rows


def test_e1_split_is_deterministic_grouped_and_two_class():
    rows = _rows()
    first, support = build_family_assignment(rows, seed=42)
    second, support2 = build_family_assignment(rows, seed=42)
    assert first == second
    assert support == support2
    assert validate_family_assignment(rows, first) == []
    assert support["family_counts"] == {"train": 7, "validation": 2, "test": 1}
    assert all(support["class_support"][split][label] > 0
               for split in ("train", "validation", "test")
               for label in ("negative", "positive"))


def test_e1_split_rejects_insufficient_negative_families():
    rows = _rows()
    rows = [r for r in rows if r["is_transaction"] == "1" or r["sender_family_id"] in {"f0", "f1"}]
    with pytest.raises(ValueError, match="fewer than three mixed-class families"):
        build_family_assignment(rows, seed=42)


def test_e1_split_writer_freezes_metadata_and_refuses_overwrite(tmp_path):
    dataset = tmp_path / "source"
    dataset.mkdir()
    rows = _rows()
    with (dataset / "gt_emails.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=["email_id", "sender_family_id", "is_transaction"])
        writer.writeheader()
        writer.writerows(rows)
    (dataset / "meta.json").write_text(json.dumps({"generator_version": "test-v1"}), encoding="utf-8")
    out, meta = tmp_path / "split.csv", tmp_path / "split.json"
    result = write_split(str(dataset), str(out), str(meta), seed=42)
    assert result["frozen"] is True
    assert len(list(csv.DictReader(out.open(encoding="utf-8")))) == len(rows)
    assert json.loads(meta.read_text(encoding="utf-8"))["assignment_sha256"] == result["assignment_sha256"]
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        write_split(str(dataset), str(out), str(meta), seed=42)


def test_e1_validation_only_loads_train_and_validation_bodies(tmp_path, monkeypatch):
    from pipeline.email_processing.src.models import e1_v2

    dataset = tmp_path / "source"
    dataset.mkdir()
    assignments = {"f0": "train", "f1": "validation", "f2": "test"}
    labels, split_rows, bodies = [], [], {}
    for family, split in assignments.items():
        for index in range(12 if split == "train" else 6):
            label = index % 2
            email_id = f"{family}-{index}"
            template = "txn" if label else "promo"
            labels.append({"email_id": email_id, "sender_family_id": family,
                           "is_transaction": str(label), "template_id": template,
                           "noise_level": "clean"})
            split_rows.append({"email_id": email_id, "sender_family_id": family, "split": split})
            bodies[email_id] = {"message_id": email_id, "subject": "Payment debited Rs 120" if label else "Sale offer 20%",
                                "body_text": f"{template} message number {index} {family}"}
    with (dataset / "gt_emails.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(labels[0]))
        writer.writeheader(); writer.writerows(labels)
    with (dataset / "meta.json").open("w", encoding="utf-8") as stream:
        json.dump({"generator_version": "fixture-v1"}, stream)
    split_path = tmp_path / "split.csv"
    with split_path.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(split_rows[0]))
        writer.writeheader(); writer.writerows(split_rows)

    loaded = []
    def fake_load_bodies(_dataset, ids):
        loaded.extend(ids)
        assert all(assignments[next(r["sender_family_id"] for r in labels if r["email_id"] == eid)] != "test" for eid in ids)
        return {eid: bodies[eid] for eid in ids}
    monkeypatch.setattr(e1_v2, "_load_bodies", fake_load_bodies)
    config = e1_v2.select_validation(str(dataset), str(split_path), str(tmp_path / "validation.json"),
                                     str(tmp_path / "model.pkl"))
    assert set(loaded).isdisjoint({r["email_id"] for r in split_rows if r["split"] == "test"})
    assert config["config_frozen"] is True and config["test_families_loaded"] is False
    assert (tmp_path / "model.pkl").exists()


def test_e2_metrics_count_correct_wrong_and_missing_once(monkeypatch):
    from pipeline.email_processing.src.models import e1_v2

    rows = [
        {"email_id": "e1", "noise_level": "heavy", "amount_paise": "12300", "txn_date": "2025-01-01",
         "direction": "DEBIT", "merchant_norm": "SHOP", "reference_id": "R123"},
        {"email_id": "e2", "noise_level": "clean", "amount_paise": "4500", "txn_date": "2025-01-02",
         "direction": "CREDIT", "merchant_norm": "PAY", "reference_id": ""},
    ]
    bodies = {"e1": {"tag": "good"}, "e2": {"tag": "missing"}}
    calls = []
    def fake_extract(email):
        calls.append(email["tag"])
        if email["tag"] == "good":
            return {"amount_paise": 12300, "txn_date": "2025-01-01", "direction": "DEBIT",
                    "merchant_norm": "SHOP", "reference_id": "R123"}
        return {"amount_paise": 4501, "txn_date": None, "direction": "CREDIT",
                "merchant_norm": "PAY", "reference_id": "unexpected"}
    monkeypatch.setattr(e1_v2, "extract_fields", fake_extract)
    metrics = e1_v2._e2_field_stats(rows, bodies)
    assert calls == ["good", "missing"]
    assert metrics["standard"]["amount_paise"]["correct"] == 1
    assert metrics["standard"]["amount_paise"]["false_positive"] == 1
    assert metrics["standard"]["txn_date"]["missed"] == 1
    assert metrics["standard"]["reference_id"]["false_positive"] == 1
    assert metrics["heavy_noise"]["merchant_norm"]["support"] == 1
