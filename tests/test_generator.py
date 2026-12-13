import csv
import hashlib
import html
import json
import re
import pytest
import random
from pathlib import Path
from datetime import date

from pipeline.email_processing.src.generator.make_dataset import main, with_mild_inflation, Txn, inject_amount_spikes
from pipeline.email_processing.src.generator.noise import apply_noise
from pipeline.email_processing.src.generator.families import FAMILIES
from pipeline.email_processing.src.generator.templates import NEGATIVE_KINDS, TEMPLATES, fmt_date, fmt_inr


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(tmp_path, name, seed=42, users=1, months=12):
    out = tmp_path / name
    main(["--seed", str(seed), "--users", str(users), "--months", str(months), "--out", str(out)])
    return out


def test_deterministic(tmp_path):
    a, b = run(tmp_path, "a"), run(tmp_path, "b")
    for f in ["emails.jsonl", "gt_emails.csv", "gt_transactions.csv", "gt_dedup.csv", "gt_recurring.csv", "gt_anomalies.csv", "gt_anomaly_details.csv", "gt_personas.csv"]:
        assert sha(a / f) == sha(b / f), f


def test_different_seed_differs(tmp_path):
    a, c = run(tmp_path, "a"), run(tmp_path, "c", seed=7)
    assert sha(a / "emails.jsonl") != sha(c / "emails.jsonl")


def test_family_and_template_counts():
    families = {f for f, _ in TEMPLATES}
    assert len(families) >= 8
    for (fam, kind), tpls in TEMPLATES.items():
        if kind not in NEGATIVE_KINDS:
            assert len(tpls) >= 2, (fam, kind)


def test_amounts_present_in_transaction_emails(tmp_path):
    out = run(tmp_path, "a")
    bodies = {}
    for line in open(out / "emails.jsonl", encoding="utf-8"):
        e = json.loads(line)
        text = re.sub(r"<[^>]+>", " ", e["body_text"]).replace(",", "")
        bodies[e["message_id"]] = text
    rows = list(csv.DictReader(open(out / "gt_transactions.csv", encoding="utf-8")))
    assert rows
    for r in rows:
        rupees = str(int(r["amount_paise"]) // 100)
        assert rupees in bodies[r["email_id"]], r["email_id"]


def test_negatives_noise_and_duplicates(tmp_path):
    out = run(tmp_path, "a")
    gt = list(csv.DictReader(open(out / "gt_emails.csv", encoding="utf-8")))
    assert any(r["is_transaction"] == "0" for r in gt)
    assert {r["noise_level"] for r in gt} == {"clean", "moderate", "heavy"}
    assert len(list(csv.DictReader(open(out / "gt_dedup.csv", encoding="utf-8")))) > 0


def test_schema_columns(tmp_path):
    out = run(tmp_path, "a")
    header = open(out / "gt_transactions.csv", encoding="utf-8").readline().strip().split(",")
    assert header == ["txn_id", "email_id", "user_id", "direction", "amount_paise", "currency", "txn_date",
                      "merchant_norm", "category", "txn_type", "dedup_group_id", "reference_id"]


def test_hard_negative_manifest_and_rendered_content(tmp_path):
    out = run(tmp_path, "hardneg", users=2, months=12)
    with open(out / "emails.jsonl", encoding="utf-8") as f:
        email_rows = [json.loads(line) for line in f]
    emails = {row["message_id"]: row for row in email_rows}
    labels = {row["email_id"]: row for row in csv.DictReader(open(out / "gt_emails.csv", encoding="utf-8"))}
    txns = list(csv.DictReader(open(out / "gt_transactions.csv", encoding="utf-8")))
    txn_by_group = {row["dedup_group_id"]: row for row in txns}
    with open(out / "gt_hard_negatives.csv", encoding="utf-8", newline="") as f:
        manifest = list(csv.DictReader(f))
    assert manifest
    assert len({row["negative_email_id"] for row in manifest}) == len(manifest)
    assert list(manifest[0]) == ["negative_email_id", "user_id", "matched_dedup_group_id", "matched_amount_paise", "matched_date"]
    for row in manifest:
        email_id = row["negative_email_id"]
        assert sum(e["message_id"] == email_id for e in email_rows) == 1
        assert email_id in labels and email_id in emails
        assert labels[email_id]["is_transaction"] == "0"
        assert labels[email_id]["user_id"] == row["user_id"]
        txn = txn_by_group[row["matched_dedup_group_id"]]
        assert txn["user_id"] == row["user_id"]
        assert txn["direction"] == "DEBIT" and txn["txn_type"] == "PURCHASE"
        assert txn["amount_paise"] == row["matched_amount_paise"]
        assert txn["txn_date"] == row["matched_date"]
        body = re.sub(r"<[^>]+>", " ", emails[email_id]["body_text"])
        amount, day = int(row["matched_amount_paise"]), date.fromisoformat(row["matched_date"])
        normalized_body = re.sub(r"\s+", " ", body).strip()
        expected_amounts = [re.sub(r"\s+", " ", fmt_inr(amount, style)).strip() for style in range(4)]
        assert any(expected in normalized_body for expected in expected_amounts)
        expected_dates = [re.sub(r"\s+", " ", fmt_date(day, style)).strip() for style in range(4)]
        assert any(expected in normalized_body for expected in expected_dates)
        lower = re.sub(r"\s+", " ", (emails[email_id]["subject"] + " " + body).lower()).strip()
        assert any(term in lower for term in ("failed", "declined", "could not be completed"))

        def matches_noise_word(actual, expected):
            if actual == expected:
                return True
            return any(actual == expected[:i] + expected[i + 1] + expected[i] + expected[i + 2:]
                       for i in range(len(expected) - 1))

        tokens = re.findall(r"[a-z]+", lower)
        negative_indicators = ("no amount has been debited", "amount will not be debited")
        assert any(
            any(matches_noise_word(actual, expected) for actual, expected in zip(tokens[i:i + len(phrase.split())], phrase.split()))
            for phrase in negative_indicators
            for i in range(len(tokens) - len(phrase.split()) + 1)
        )


def test_new_families_are_registered_with_templates():
    expected = {
        "pantrylane": ("PANTRYLANE", "Groceries"),
        "homeharbor": ("HOMEHARBOR", "Shopping"),
        "railnest": ("RAILNEST", "Travel"),
        "metrogrid": ("METROGRID", "Utilities"),
        "readcloud": ("READCLOUD", "Subscriptions"),
    }
    for family_id, (merchant, category) in expected.items():
        info = FAMILIES[family_id]
        assert info["merchant"] == merchant
        assert info["category"] == category
        assert info["role"] == "merchant"
        assert info["domain"].endswith(".example")
        kind = {"Groceries": "receipt", "Shopping": "receipt", "Travel": "receipt",
                "Utilities": "paid", "Subscriptions": "renewal"}[category]
        assert len(TEMPLATES[(family_id, kind)]) >= 2


def test_generated_sender_families_have_valid_domains_and_active_target(tmp_path):
    out = run(tmp_path, "family_coverage", users=8, months=24)
    with open(out / "gt_emails.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    active = {row["sender_family_id"] for row in rows}
    with open(out / "emails.jsonl", encoding="utf-8") as f:
        emails = [json.loads(line) for line in f]
    domains = {row["message_id"]: row["sender_domain"] for row in emails}
    assert 30 <= len(active) <= 40
    assert all(family in FAMILIES for family in active)
    assert all(FAMILIES[family]["domain"].endswith(".example") for family in active)
    assert all(domains[row["email_id"]] == FAMILIES[row["sender_family_id"]]["domain"] for row in rows)


def test_anomaly_baseline_severity_and_representation_ground_truth(tmp_path):
    out = run(tmp_path, "anomaly", users=3, months=24)
    txns = list(csv.DictReader(open(out / "gt_transactions.csv", encoding="utf-8")))
    details = list(csv.DictReader(open(out / "gt_anomaly_details.csv", encoding="utf-8")))
    labels = list(csv.DictReader(open(out / "gt_anomalies.csv", encoding="utf-8")))
    assert {r["anomaly_type"] for r in details} >= {"AMOUNT_SPIKE", "NEW_MERCHANT", "UNUSUAL_FREQUENCY", "BILL_INCREASE"}
    by_group = {row["dedup_group_id"]: row for row in txns}
    for detail in details:
        baseline = int(detail["baseline_amount_paise"])
        amount = int(detail["anomaly_amount_paise"])
        ratio = float(detail["severity_ratio"])
        if detail["anomaly_type"] in ("AMOUNT_SPIKE", "BILL_INCREASE"):
            assert baseline > 0 and amount >= baseline
        else:
            assert baseline == 0
        if detail["anomaly_type"] == "AMOUNT_SPIKE":
            assert len(detail["history_keys"].split(";")) >= 3
            assert amount / baseline >= 3
            assert int(detail["history_count"]) <= 5
            assert int(detail["original_amount_paise"]) > 0
        if detail["anomaly_type"] == "BILL_INCREASE":
            assert amount >= (baseline * 125 + 99) // 100
        assert ratio == pytest.approx(amount / baseline if baseline else 0.0, abs=0.0001)
        members = [row for row in txns if row["dedup_group_id"] == detail["dedup_group_id"]]
        assert members and all(int(row["amount_paise"]) == amount for row in members)
        expected_ids = {row["txn_id"] for row in members}
        labeled_ids = {row["txn_id"] for row in labels if row["txn_id"] in expected_ids}
        assert labeled_ids == expected_ids


def test_anomaly_history_insufficient_history_is_skipped():
    txns = [Txn(f"U001-X{i}", date(2025, 1, i), "DEBIT", 10000, "SHOP", "Shopping", "PURCHASE", str(i))
            for i in (1, 2, 3)]
    result = inject_amount_spikes(txns, random.Random(42))
    assert not any(d["anomaly_type"] == "AMOUNT_SPIKE" for d in result.values())


def test_stage1_taxonomy_examples_have_linked_transaction_emails(tmp_path):
    out = run(tmp_path, "stage1", users=2, months=12)
    txns = list(csv.DictReader(open(out / "gt_transactions.csv", encoding="utf-8")))
    labels = {r["email_id"]: r for r in csv.DictReader(open(out / "gt_emails.csv", encoding="utf-8"))}
    with open(out / "emails.jsonl", encoding="utf-8") as f:
        emails = {r["message_id"]: r for r in map(json.loads, f)}
    expected = {
        ("Health", "PURCHASE", "DEBIT"),
        ("Other", "OTHER_INCOME", "CREDIT"),
        ("Transfer", "SELF_TRANSFER", "DEBIT"),
        ("Other", "OTHER", "DEBIT"),
    }
    observed = {(r["category"], r["txn_type"], r["direction"]) for r in txns}
    assert expected <= observed
    for category, txn_type, direction in expected:
        for row in [r for r in txns if (r["category"], r["txn_type"], r["direction"]) == (category, txn_type, direction)]:
            assert row["email_id"] in emails and row["email_id"] in labels
            assert labels[row["email_id"]]["is_transaction"] == "1"
            assert labels[row["email_id"]]["user_id"] == row["user_id"]
            assert emails[row["email_id"]]["sender_domain"].endswith(".example")
    keys = {r["dedup_group_id"] for r in txns}
    assert all(r["dedup_group_id"] in keys for r in txns)
    assert all(r["user_id"] == r["email_id"].split("-")[0] for r in txns)



def test_stage2_recurrence_and_spending_patterns(tmp_path):
    out = run(tmp_path, "stage2", seed=42, users=8, months=24)
    txns = list(csv.DictReader(open(out / "gt_transactions.csv", encoding="utf-8")))
    series = list(csv.DictReader(open(out / "gt_recurring.csv", encoding="utf-8")))
    emails = {r["message_id"]: r for r in map(json.loads, open(out / "emails.jsonl", encoding="utf-8"))}
    assert {r["period_type"] for r in series} >= {"WEEKLY", "QUARTERLY", "ANNUAL", "MONTHLY"}
    for row in series:
        days = row["events"].split(";")
        members = [r for r in txns if r["user_id"] == row["user_id"] and r["merchant_norm"] == row["merchant_norm"] and r["txn_date"] in days]
        assert len({r["dedup_group_id"] for r in members}) == len(days)
        assert len(days) >= (2 if row["period_type"] == "ANNUAL" else 3)
    festival = [r for r in txns if r["merchant_norm"] == "FESTIVE MARKET"]
    insurance = [r for r in txns if r["merchant_norm"] == "SUREHARBOR" and r["txn_type"] == "BILL"]
    assert festival and insurance
    assert all(int(r["txn_date"][5:7]) in (10, 11) for r in festival)
    assert all(r["txn_type"] == "PURCHASE" and r["category"] == "Shopping" for r in festival)
    assert all(r["txn_type"] == "BILL" and r["category"] == "Other" for r in insurance)
    assert with_mild_inflation(10000, 0) == 10000
    assert with_mild_inflation(10000, 12) == 10200
    assert with_mild_inflation(10000, 24) == 10400
    assert with_mild_inflation(10001, 12) == 10201



def test_stage3_persona_and_sender_styles_are_emitted(tmp_path):
    out = run(tmp_path, "stage3_styles", seed=42, users=8, months=24)
    personas = list(csv.DictReader(open(out / "gt_personas.csv", encoding="utf-8")))
    assert {r["persona_type"] for r in personas} == {"student", "salaried", "freelancer", "family"}
    per_user = {r["user_id"]: r["persona_type"] for r in personas}
    emails = [json.loads(line) for line in open(out / "emails.jsonl", encoding="utf-8")]
    assert all(e["persona_type"] == per_user[e["message_id"].split("-")[0]] for e in emails)
    with open(out / "gt_emails.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    active = {r["sender_family_id"] for r in rows}
    active_roles = {FAMILIES[f]["role"] for f in active}
    active_banks = {f for f in active if FAMILIES[f]["role"] == "bank"}
    assert len(active_banks) >= 2
    assert {"card_issuer", "payment_app", "payroll", "merchant"} <= active_roles
    family_subjects = {e["sender_domain"] for e in emails}
    assert all(FAMILIES[f]["domain"] in family_subjects for f in active)


def test_heavy_noise_truncates_real_body_content_deterministically():
    original = " ".join(["aa bb cc dd ee ff gg hh ii jj"] * 12)
    subject_a, heavy_a = apply_noise("notice", original, "heavy", random.Random(42))
    subject_b, heavy_b = apply_noise("notice", original, "heavy", random.Random(42))
    visible = re.sub(r"<[^>]+>", "", heavy_a)
    assert len(visible) < len(original)
    assert visible.strip().startswith(original[:20])
    assert heavy_a == heavy_b and subject_a == subject_b
    _, clean = apply_noise("notice", original, "clean", random.Random(42))
    assert clean == original
    _, moderate = apply_noise("notice", original, "moderate", random.Random(42))
    assert "<html>" not in moderate


def test_heavy_truncation_keeps_transaction_gt_and_length_metadata(tmp_path):
    out = run(tmp_path, "stage3_trunc", seed=42, users=8, months=24)
    emails = {r["message_id"]: r for r in map(json.loads, open(out / "emails.jsonl", encoding="utf-8"))}
    labels = {r["email_id"]: r for r in csv.DictReader(open(out / "gt_emails.csv", encoding="utf-8"))}
    txns = list(csv.DictReader(open(out / "gt_transactions.csv", encoding="utf-8")))
    noise_by_id = {r["email_id"]: r["noise_level"] for r in labels.values()}
    heavy = [e for eid, e in emails.items() if noise_by_id[eid] == "heavy"]
    assert heavy
    for e in heavy:
        visible = html.unescape(re.sub(r"<[^>]+>", "", e["body_text"]))
        assert len(visible.strip()) < e["body_length_before_noise"]
    for row in txns:
        assert row["email_id"] in emails and row["email_id"] in labels
        assert labels[row["email_id"]]["is_transaction"] == "1"
        assert labels[row["email_id"]]["user_id"] == row["user_id"]
        assert row["email_id"].split("-")[0] == row["user_id"]

