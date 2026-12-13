"""Generate, validate, and reproduce the corrected Cirrus Ledger contribution."""
from __future__ import annotations

import argparse
import csv
import hashlib
import html
import importlib.util
import json
import random
import re
import sys
import tempfile
import zipfile
from collections import Counter
from datetime import date, datetime, timezone
from decimal import Decimal
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path

SCRIPT_VERSION = "2.0.0"
FAMILY_ID = "cirrus_ledger_family"
DOMAIN = "notices.cirrusledger.example"
EMAIL_COLUMNS = ["email_id", "user_id", "sender_family_id", "template_id", "is_transaction", "noise_level"]
TXN_COLUMNS = ["email_id", "user_id", "direction", "amount_paise", "currency", "txn_date", "merchant_norm", "txn_type", "reference_id"]
FILES = ("gt_emails.csv", "gt_transactions.csv", "emails.jsonl", "provenance.json")
NOISE_LEVELS = ("clean", "moderate", "heavy")

AMOUNTS = (
    (125050, "₹1,250.50"), (2500000, "INR 25,000.00"), (87500, "Rs. 875.00"),
    (12500000, "₹1,25,000.00"), (499900, "Rs 4,999.00"), (310075, "INR 3,100.75"),
    (65000, "₹650.00"), (1850000, "Rs. 18,500.00"), (29900, "INR 299.00"),
    (720000, "₹7,200.00"), (5500000, "Rs 55,000.00"), (149500, "INR 1,495.00"),
)
MERCHANTS = ("NORTHSTAR GROCER", "METROLINE TRANSIT", "CEDAR PHARMACY", "LANTERN CAFE", "HARBOR BOOKS")
TYPE_SEQUENCE = ("OTHER_INCOME", "REFUND", "BILL", "SUBSCRIPTION", "PURCHASE")
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%d %b %Y", "%d %B %Y")


class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def text(self):
        return " ".join(self.parts)


def visible_text(value: str) -> str:
    parser = VisibleText()
    parser.feed(value)
    return html.unescape(parser.text())


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _swap_typos(text: str, rng: random.Random, probability: float) -> str:
    def change(match):
        word = match.group(0)
        if len(word) >= 5 and any(ch.islower() for ch in word) and rng.random() < probability:
            pos = rng.randrange(1, len(word) - 2)
            return word[:pos] + word[pos + 1] + word[pos] + word[pos + 2:]
        return word
    return re.sub(r"[A-Za-z]{5,}", change, text)


def _typos_outside_targets(text: str, protected: list[str], rng: random.Random, probability: float) -> str:
    unique = sorted({part for part in protected if part}, key=len, reverse=True)
    if not unique:
        return _swap_typos(text, rng, probability)
    pattern = re.compile("|".join(re.escape(part) for part in unique), re.IGNORECASE)
    out, cursor = [], 0
    for match in pattern.finditer(text):
        out.append(_swap_typos(text[cursor:match.start()], rng, probability))
        out.append(match.group(0))
        cursor = match.end()
    out.append(_swap_typos(text[cursor:], rng, probability))
    return "".join(out)


def _money(index: int) -> tuple[int, str]:
    return AMOUNTS[index % len(AMOUNTS)]


def _txn_date(index: int) -> date:
    year = 2025 if index < 36 else 2026
    month = (index * 5 + 1) % 12 + 1
    day = (index * 7 + 2) % 27 + 1
    return date(year, month, day)


def _transaction_copy(index: int, rng: random.Random) -> dict:
    email_id = f"CIRRUSV2-E{index + 1:03d}"
    user_id = f"CIRRUS-U{(index * 5 % 6) + 1:02d}"
    txn_type = TYPE_SEQUENCE[index % len(TYPE_SEQUENCE)]
    direction = "CREDIT" if txn_type in {"OTHER_INCOME", "REFUND"} else "DEBIT"
    merchant = {
        "OTHER_INCOME": "CIRRUS REWARDS", "REFUND": "PAPERBIRD MARKET",
        "BILL": "TIDEWAY UTILITIES", "SUBSCRIPTION": "ORBITAL CLOUD",
        "PURCHASE": MERCHANTS[(index // len(TYPE_SEQUENCE)) % len(MERCHANTS)],
    }[txn_type]
    amount_paise, amount_text = _money(index + 3)
    txn_day = _txn_date(index)
    date_text = txn_day.strftime(DATE_FORMATS[index % len(DATE_FORMATS)])
    reference_id = f"C2{rng.randrange(100000000, 999999999)}" if index % 4 else ""
    variants = rng.randrange(3)

    if txn_type == "OTHER_INCOME":
        subjects = ("Reward credit recorded", "Account reward received", "Cirrus points converted")
        bodies = (
            f"A reward credit of {amount_text} from {merchant} was received on {date_text}. Ref: {reference_id or 'unavailable'}. The credit is posted to your account. Additional reward information is available in your account centre.",
            f"Credit notice\nSource: {merchant}\nValue: {amount_text}\nPosted: {date_text}\nThis reward credit was received. Reference {reference_id or 'unavailable'}. For questions, use the secure account centre.",
            f"Your rewards account received {amount_text} from {merchant} on {date_text}; the credit has posted. Confirmation {reference_id or 'unavailable'}. Review reward terms in the account centre.",
        )
        anchor = "reward credit"
        template_id = f"layout_credit_{variants + 1}"
    elif txn_type == "REFUND":
        subjects = ("Refund completed", "Purchase reversal posted", "Credit for returned order")
        bodies = (
            f"Refund complete: {amount_text} was credited for {merchant} on {date_text}. Reference {reference_id or 'unavailable'}. The credit is now visible in account activity. See the help centre for return details.",
            f"A refund credit of {amount_text} for {merchant} has been credited to your account. Date: {date_text}. Return reference {reference_id or 'unavailable'}. The original purchase is not charged again.",
            f"We completed the {merchant} refund. Amount credited: {amount_text}; posting date: {date_text}. Ref {reference_id or 'unavailable'}. Further order details remain available in your account history.",
        )
        anchor = "credited"
        template_id = f"layout_refund_{variants + 1}"
    elif txn_type == "BILL":
        subjects = ("Utility bill settled", "Tideway payment receipt", "Your service bill is paid")
        bodies = (
            f"Your TIDEWAY UTILITIES bill was paid: {amount_text} on {date_text}. Account debit confirmed. Receipt reference {reference_id or 'unavailable'}. Keep this notice for your records.",
            f"Payment receipt\nBiller: TIDEWAY UTILITIES\nPaid amount: {amount_text}\nDebit date: {date_text}\nThe bill payment is complete. Ref {reference_id or 'unavailable'}. This receipt is available in your account centre.",
            f"We received payment for your TIDEWAY UTILITIES bill. Your account was debited {amount_text} on {date_text}. Confirmation {reference_id or 'unavailable'}. No further action is needed for this bill.",
        )
        anchor = "was paid"
        template_id = f"layout_bill_{variants + 1}"
    elif txn_type == "SUBSCRIPTION":
        subjects = ("Subscription renewal posted", "Orbital Cloud monthly charge", "Membership payment complete")
        bodies = (
            f"The ORBITAL CLOUD subscription renewed for {amount_text} on {date_text}. The amount was debited from your account. Reference {reference_id or 'unavailable'}. Manage future renewals in settings.",
            f"Renewal receipt\nService: ORBITAL CLOUD\nCharge: {amount_text}\nDate: {date_text}\nSubscription payment completed and was debited. Ref {reference_id or 'unavailable'}. Your current plan remains active.",
            f"Your recurring ORBITAL CLOUD membership charge of {amount_text} was debited on {date_text}. Confirmation ID {reference_id or 'unavailable'}. You can view the renewal schedule in settings.",
        )
        anchor = "was debited"
        template_id = f"layout_subscription_{variants + 1}"
    else:
        merchant = MERCHANTS[(index // len(TYPE_SEQUENCE)) % len(MERCHANTS)]
        subjects = ("Card purchase approved", "Payment confirmation", "Purchase receipt")
        bodies = (
            f"Card activity: your account was debited {amount_text} at {merchant} on {date_text}. Reference {reference_id or 'unavailable'}. This confirms a completed purchase. Account details are available in the secure app.",
            f"Payment complete\nMerchant: {merchant}\nAmount paid: {amount_text}\nDate of debit: {date_text}\nYour account was debited. Receipt {reference_id or 'unavailable'}. Keep this notice for your records.",
            f"A purchase for {amount_text} at {merchant} was approved on {date_text}. The amount was charged to your account. Confirmation {reference_id or 'unavailable'}. Visit the account centre for further details.",
        )
        anchor = "was debited" if variants != 2 else "was charged"
        template_id = f"layout_purchase_{variants + 1}"

    subject, body = subjects[variants], bodies[variants]
    type_terms = {
        "OTHER_INCOME": ["reward", "rewards", "credit"], "REFUND": ["refund", "credited"],
        "BILL": ["bill", "paid", "debited"], "SUBSCRIPTION": ["subscription", "membership", "debited"],
        "PURCHASE": ["purchase", "debited", "charged"],
    }
    protected = [amount_text, date_text, merchant, reference_id, anchor, *type_terms[txn_type]]
    return {
        "label": {"email_id": email_id, "user_id": user_id, "sender_family_id": FAMILY_ID,
                  "template_id": template_id, "is_transaction": "1", "noise_level": ""},
        "txn": {"email_id": email_id, "user_id": user_id, "direction": direction,
                "amount_paise": str(amount_paise), "currency": "INR", "txn_date": txn_day.isoformat(),
                "merchant_norm": merchant, "txn_type": txn_type, "reference_id": reference_id},
        "email": {"message_id": email_id, "sender_domain": DOMAIN, "received_at": txn_day.isoformat(),
                  "subject": subject, "body_text": body},
        "protected": protected,
    }


NEGATIVE_CASES = [
    # Monthly statements: summaries and activity notices, no money movement.
    ("A monthly statement is ready for review. It summarizes posted activity through 31 January 2025; no payment is initiated by this message. Open the secure account centre to view the statement.", "Statement available for January", "2025-02-01", "no payment is initiated by this message"),
    ("Your account activity digest groups card purchases and credits already recorded during February. It is an informational summary only; no new transaction is created here. The full statement is available online.", "February account activity digest", "2025-03-02", "no new transaction is created here"),
    ("Statement delivery notice\nPeriod: March 2025\nThe attached summary is informational and does not request or confirm a payment. No funds are moved by sending this notice. Contact support through the app for access help.", "Your March summary is ready", "2025-04-01", "No funds are moved"),
    ("A quarterly activity report is available. It lists prior account events and balances as of 30 June 2025; this email itself records no account movement. Sign in to view the report securely.", "Quarterly report published", "2025-07-01", "records no account movement"),
    # Bill reminders: due information, not completed payments.
    ("Tideway Utilities shows a bill of INR 1,240.00 due on 12 August 2025. This is a reminder only; nothing has been debited. Choose a payment method in the app if you wish to pay.", "Reminder: Tideway bill due 12 August", "2025-08-01", "nothing has been debited"),
    ("Upcoming service date: 05/09/2025. Your estimated service charge is ₹980.00. No payment has been submitted or confirmed; this notice does not debit your account.", "Service payment date approaching", "2025-08-28", "does not debit your account"),
    ("The Orbital Cloud invoice is ready. Please review the amount of Rs. 1,499.00 before its due date, 18 October 2025. This message is an invoice notice, not a completed charge.", "Invoice ready for review", "2025-10-04", "not a completed charge"),
    ("A reminder for the water service bill: payment is due by 7 November 2025. The displayed estimate is INR 720.00. Your account has not been charged by this reminder.", "Water service due-date reminder", "2025-11-01", "has not been charged"),
    # Failed attempts: explicit reversal/decline with no debit.
    ("We could not authorize the attempted Metroline payment of ₹640.00 on 14 December 2025. The request was declined, and no amount was debited. Try another method if you still want to pay.", "Payment attempt declined", "2025-12-14", "no amount was debited"),
    ("Payment status: unsuccessful\nMerchant: Harbor Books\nRequested: Rs 2,180.00\nThe bank rejected the request on 09/01/2026. No completed purchase or account debit occurred.", "Your Harbor Books request did not go through", "2026-01-09", "No completed purchase or account debit occurred"),
    ("Your card authorization for a Cedar Pharmacy order was reversed before capture. The proposed total was INR 875.00; the account was not charged on 22 February 2026. No transaction was completed.", "Authorization reversed before capture", "2026-02-22", "the account was not charged"),
    ("The payment service could not reach the merchant. A request for ₹3,450.00 was cancelled on 16 March 2026. Funds were not taken from your account; this is not a payment receipt.", "Payment request cancelled", "2026-03-16", "Funds were not taken"),
    # Promotions: price/discount information is not a purchase.
    ("Spring partner offer: save 18% on selected kitchen items. Listed prices begin at INR 799.00. This is advertising only and is not confirmation that you bought anything.", "Spring offers from partner stores", "2026-04-03", "is not confirmation that you bought anything"),
    ("Members can compare travel deals this week, including fares from Rs. 2,450.00. Browse the catalogue at your convenience; no booking or charge is made by reading this promotion.", "Member travel catalogue", "2026-05-07", "no booking or charge is made"),
    ("A limited-time 10% saving is available on Cedar Pharmacy wellness products. Offer ends 30 June 2026. No order was placed and no money moved as a result of this offer email.", "Wellness offer ends soon", "2026-06-25", "No order was placed and no money moved"),
    ("Summer collection announcement: selected Harbor Books titles are priced from ₹399.00. This promotional catalogue contains prices only; it does not represent a sale to you.", "New titles in the summer catalogue", "2026-07-02", "does not represent a sale to you"),
    # Security and verification notices: no financial event.
    ("A new browser was used to sign in at 08:14 on 11 August 2026. If this was not you, secure the account. The alert itself does not indicate a transaction.", "New sign-in detected", "2026-08-11", "does not indicate a transaction"),
    ("Verification code requested for account access: 684219. Never share this code with anyone. It is for login security and does not authorize or confirm a payment.", "Your login verification code", "2026-09-05", "does not authorize or confirm a payment"),
    ("Profile security settings were updated on 03/10/2026. No payment credentials were used and no account movement is associated with this security notice.", "Security settings updated", "2026-10-03", "no account movement is associated"),
    ("We blocked a sign-in from an unrecognized device at 21:05 on 17 November 2026. Review your sessions in the app. This access alert is not a debit or credit notification.", "Unrecognized sign-in blocked", "2026-11-17", "not a debit or credit notification"),
    # Pending payment requests: explicitly incomplete.
    ("Your request to pay Northstar Grocer, INR 1,875.00, is waiting for confirmation. The status remains pending as of 02 December 2025; your account has not been debited.", "Payment awaiting confirmation", "2025-12-02", "remains pending"),
    ("Transfer instruction received\nTo: Metroline Transit\nAmount requested: ₹520.00\nApproval is still pending. No funds have left the account on 19 January 2026.", "Approval needed for transfer", "2026-01-19", "No funds have left the account"),
    ("The merchant has not confirmed the order for Rs. 6,200.00. We have placed the request on hold, not completed a purchase. No charge was posted on 27 April 2026.", "Order confirmation still pending", "2026-04-27", "not completed a purchase"),
    ("Payment request status: processing\nMerchant: Lantern Cafe\nRequested amount: INR 455.00\nA final result is not available yet; no debit is confirmed as of 06 October 2026.", "We are still processing your request", "2026-10-06", "no debit is confirmed"),
]

NEGATIVE_PREFIXES = (
    "This statement notice records no new transaction. ",
    "This activity digest only summarizes earlier account events. ",
    "The report is informational; it does not move money. ",
    "This quarterly summary confirms no new payment. ",
    "No bill payment has been completed by this reminder. ",
    "This is a due-date alert, not a debit notification. ",
    "The invoice is awaiting action; no charge has posted. ",
    "No service payment is confirmed in this reminder. ",
    "The attempted payment failed and no funds were taken. ",
    "This request was rejected before any purchase completed. ",
    "The card authorization ended without an account charge. ",
    "The cancelled request did not transfer any money. ",
    "This catalogue advertises products; no purchase is confirmed. ",
    "Browsing these travel offers does not book or charge a fare. ",
    "This discount message does not record an order. ",
    "The listed prices are promotional, not a completed sale. ",
    "This security alert does not report a financial transaction. ",
    "The login code is for access only, not a payment. ",
    "This profile notice is unrelated to account movement. ",
    "The blocked sign-in produced no debit or credit event. ",
    "This payment request is still pending; no debit is complete. ",
    "Approval is outstanding and the transfer has not moved funds. ",
    "The order has not cleared and no purchase charge was posted. ",
    "The request remains unresolved; no debit is confirmed. ",
)


def _negative_copy(index: int, noise_level: str) -> dict:
    scenario, variant = divmod(index, 4)
    body, subject, received_at, anchor = NEGATIVE_CASES[index]
    prefix = NEGATIVE_PREFIXES[index]
    body = prefix + body
    return {
        "label": {"email_id": f"CIRRUSV2-E{49 + index:03d}",
                  "user_id": f"CIRRUS-U{(index * 5 % 6) + 1:02d}",
                  "sender_family_id": FAMILY_ID, "template_id": f"notice_{scenario + 1}",
                  "is_transaction": "0", "noise_level": noise_level},
        "email": {"message_id": f"CIRRUSV2-E{49 + index:03d}", "sender_domain": DOMAIN,
                  "received_at": received_at, "subject": subject, "body_text": body},
        "protected": [prefix.strip()],
        "semantic_anchor": prefix.strip(),
    }


def _noise(subject: str, body: str, level: str, protected: list[str], rng: random.Random) -> tuple[str, str, dict]:
    original = body
    if level == "clean":
        return subject, body, {"transformed": False, "truncated": False, "visible_length_before": len(body), "visible_length_after": len(body)}
    if level == "moderate":
        body = _typos_outside_targets(body, protected, rng, 0.04)
        if "\n" in body:
            body = body.replace("\n", "\n\n")
        else:
            split = body.find(". ")
            if split >= 0:
                body = body[:split + 1] + "\n\n" + body[split + 2:]
        if rng.random() < 0.3:
            subject = subject.upper()
        body += "\n\nThis is an automated notice. Manage preferences in your account settings."
        return subject, body, {"transformed": body != original or subject != subject.lower(), "truncated": False,
                              "visible_length_before": len(original), "visible_length_after": len(body)}

    body = _typos_outside_targets(body, protected, rng, 0.08)
    base_length = len(original)
    body += "\n\nFor more information, visit the account centre. Update notification preferences in settings. This additional service information is not part of the transaction record."
    max_protected_end = max((body.find(token) + len(token) for token in protected if token and body.find(token) >= 0), default=0)
    desired_cut = int(base_length * rng.uniform(0.82, 0.90))
    cut = max(desired_cut, max_protected_end)
    cut = min(cut, base_length - 1)
    if cut < max_protected_end:
        raise ValueError("semantic/target anchor is too late for genuine heavy truncation")
    truncated_text = body[:cut]
    rows = truncated_text.split("\n")
    rendered = '<html><body><table width="100%"><tr><td style="font-family:Arial">'
    rendered += "<br>".join(f"<span style=\"color:#333\">{html.escape(row)}</span>" for row in rows)
    if rng.random() < 0.5:
        rendered += "&nbsp;&nbsp;<img src=\"cid:logo\">"
    if rng.random() < 0.7:
        rendered += "</body></html>"
    visible_length = len(visible_text(rendered))
    return subject, rendered, {"transformed": True, "truncated": True,
                              "visible_length_before": len(original), "visible_length_after": visible_length}


def _write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _load_email_families(repo: Path) -> dict:
    path = repo / "pipeline" / "email_processing" / "src" / "generator" / "families.py"
    spec = importlib.util.spec_from_file_location("email_families_for_analytics_v2_check", path)
    if spec is None or spec.loader is None:
        raise ValueError("cannot load email processing family registry")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.FAMILIES


def generate(out: Path, seed: int, timestamp: str) -> dict:
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty output directory: {out}")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    labels, txns, emails, baselines, noise_evidence = [], [], [], {}, {}
    transaction_copies = [_transaction_copy(i, rng) for i in range(48)]
    transaction_noise = [level for level in NOISE_LEVELS for _ in range(16)]
    rng.shuffle(transaction_noise)
    for row, level in zip(transaction_copies, transaction_noise):
        row["label"]["noise_level"] = level
    negative_copies = []
    extra_noise = [level for level in NOISE_LEVELS for _ in range(2)]
    rng.shuffle(extra_noise)
    for scenario in range(6):
        scenario_noise = ["clean", "moderate", "heavy", extra_noise[scenario]]
        rng.shuffle(scenario_noise)
        negative_copies.extend(_negative_copy(scenario * 4 + variant, scenario_noise[variant])
                               for variant in range(4))
    copies = transaction_copies + negative_copies
    # IDs are assigned independently of class/noise and then shuffled with the recorded seed.
    ids = [f"CIRRUSV2-E{i:03d}" for i in range(1, 73)]
    rng.shuffle(ids)
    for row, email_id in zip(copies, ids):
        row["label"]["email_id"] = email_id
        row["email"]["message_id"] = email_id
        row["label"]["user_id"] = f"CIRRUS-U{rng.randrange(1, 7):02d}"
        if "txn" in row:
            row["txn"]["email_id"] = email_id
            row["txn"]["user_id"] = row["label"]["user_id"]
        if row["label"]["is_transaction"] == "1":
            txns.append(row["txn"])
        baseline = row["email"]["body_text"]
        baselines[email_id] = baseline
        subject, body, evidence = _noise(row["email"]["subject"], baseline,
                                         row["label"]["noise_level"], row["protected"], rng)
        if row["label"]["is_transaction"] == "0" and row["semantic_anchor"].casefold() not in visible_text(body).casefold():
            raise ValueError("noise removed a negative semantic anchor")
        row["email"]["subject"], row["email"]["body_text"] = subject, body
        noise_evidence[email_id] = evidence
        labels.append(row["label"])
        emails.append(row["email"])
    labels.sort(key=lambda x: x["email_id"])
    txns.sort(key=lambda x: x["email_id"])
    emails.sort(key=lambda x: x["message_id"])
    _write_csv(out / "gt_emails.csv", EMAIL_COLUMNS, labels)
    _write_csv(out / "gt_transactions.csv", TXN_COLUMNS, txns)
    (out / "emails.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in emails), encoding="utf-8", newline="")
    noise_counts = Counter(row["noise_level"] for row in labels)
    transform_counts = Counter(row["noise_level"] for row in labels if noise_evidence[row["email_id"]]["transformed"])
    truncate_counts = Counter(row["noise_level"] for row in labels if noise_evidence[row["email_id"]]["truncated"])
    manifest = {
        "bundle_name": "cirrus_ledger_v2", "bundle_version": "2.0.0", "schema_version": "1.0",
        "ownership": "FINANCIAL_ANALYTICS", "contributor_role": "FINANCIAL_ANALYTICS",
        "authoring": "Financial-analytics-directed synthetic data design; generated by deterministic script; no human manual authorship is claimed",
        "generation_method": "Deterministic Python script with fixed seed",
        "generator_script": "pipeline/financial_analytics/scripts/generate_stress_cirrus_ledger_v2.py",
        "generator_script_version": SCRIPT_VERSION, "generated_at_utc": timestamp, "seed": seed,
        "email_count": len(emails), "gt_email_count": len(labels), "gt_transaction_count": len(txns),
        "class_counts": {"transaction": sum(x["is_transaction"] == "1" for x in labels),
                         "non_transaction": sum(x["is_transaction"] == "0" for x in labels)},
        "sender_family": {"sender_family_id": FAMILY_ID, "sender_domain": DOMAIN,
                          "description": "Cirrus Ledger fictional account notices and payment receipts"},
        "contract_version": "KubIQ shared contract (pipeline/shared/contracts.py); E1/E2 stress protocol schema 1.0",
        "scenario_specification": "financial analytics stress family scenarios specification v2.0.0",
        "scenario_specification_version": "2.0.0", "synthetic_only": True,
        "used_for_training_validation_tuning_or_model_selection": False,
        "frozen": True, "freeze_date": timestamp[:10],
        "families": [{"sender_family_id": FAMILY_ID, "sender_domain": DOMAIN, "contributor": "ANALYTICS",
                       "created_at": timestamp[:10], "construction_method": "Financial-analytics-directed deterministic script; seed recorded in manifest",
                       "negative_labels_reviewed": True,
                       "negative_label_review_method": "Automated deterministic semantic-rule validation; no independent human review is claimed."}],
        "scenarios": ["purchases", "utility bills", "subscriptions", "credited refunds", "reward credits",
                      "statement summaries", "bill reminders", "failed payments", "promotions", "security and OTP notices", "pending payments"],
        "noise_definition": {
            "clean": "Canonical plain-text body without injected noise.",
            "moderate": "Deterministic 4% adjacent-letter swaps in unprotected prose, line-spacing perturbation, optional subject uppercasing, and an automated footer; amount/date/merchant/reference/meaning anchors are protected.",
            "heavy": "Deterministic 8% adjacent-letter swaps in unprotected prose, truncation to 82-90% while preserving target/meaning anchors, then HTML wrapping; visible body text is validated shorter than its canonical source."
        },
        "noise_counts": dict(sorted(noise_counts.items())),
        "noise_transformed_counts": dict(sorted(transform_counts.items())),
        "noise_truncated_counts": dict(sorted(truncate_counts.items())),
        "dedup_scenarios": {"included": False, "reason": "The stress transaction GT schema has no dedup-group field; one transaction email per distinct underlying transaction is retained."},
        "file_sha256": {name: sha256(out / name) for name in FILES[:3]},
    }
    (out / "provenance.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    validate(out, baselines)
    return manifest


def _csv(path: Path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        return list(reader.fieldnames or []), list(reader)


def validate(root: Path, canonical_bodies: dict[str, str] | None = None) -> dict:
    if {p.name for p in root.iterdir() if p.is_file()} != set(FILES):
        raise ValueError("bundle directory must contain exactly the four protocol files")
    email_fields, labels = _csv(root / "gt_emails.csv")
    txn_fields, txns = _csv(root / "gt_transactions.csv")
    if email_fields != EMAIL_COLUMNS or txn_fields != TXN_COLUMNS:
        raise ValueError("CSV schema does not exactly match the stress protocol")
    if len(labels) != 72 or len(txns) != 48:
        raise ValueError("v2 requires 72 label rows and 48 transaction rows")
    label_by_id = {x["email_id"]: x for x in labels}
    txn_by_id = {x["email_id"]: x for x in txns}
    lines = (root / "emails.jsonl").read_text(encoding="utf-8").splitlines()
    emails = [json.loads(line) for line in lines]
    email_by_id = {x["message_id"]: x for x in emails}
    if len(label_by_id) != len(labels) or len(email_by_id) != len(emails) or len(txn_by_id) != len(txns):
        raise ValueError("duplicate email or transaction IDs")
    if len(emails) != 72 or set(label_by_id) != set(email_by_id):
        raise ValueError("rendered/label IDs must match exactly")
    if {k for k, v in label_by_id.items() if v["is_transaction"] == "1"} != set(txn_by_id):
        raise ValueError("transaction labels and GT rows do not link one-to-one")
    if Counter(x["noise_level"] for x in labels) != Counter({"clean": 24, "moderate": 24, "heavy": 24}):
        raise ValueError("noise levels must be balanced at 24 each")
    if Counter(x["is_transaction"] for x in labels) != Counter({"1": 48, "0": 24}):
        raise ValueError("class composition must be 48 transaction and 24 non-transaction")
    if any(set(e) != {"message_id", "sender_domain", "received_at", "subject", "body_text"} for e in emails):
        raise ValueError("JSONL rows must be directly constructible as RawEmail without extra/missing fields")
    if any(not all(isinstance(e[k], str) for k in e) for e in emails):
        raise ValueError("RawEmail field values must all be strings")
    if any(e["sender_domain"] != DOMAIN or not e["subject"].strip() or not e["body_text"].strip() for e in emails):
        raise ValueError("sender domain or rendered content invalid")
    for email in emails:
        try:
            if date.fromisoformat(email["received_at"]).isoformat() != email["received_at"]:
                raise ValueError
        except ValueError as exc:
            raise ValueError("received_at must be ISO YYYY-MM-DD") from exc
    contract_path = Path(__file__).resolve().parents[2] / "shared" / "contracts.py"
    contract_spec = importlib.util.spec_from_file_location("kubiq_analytics_v2_shared_contracts", contract_path)
    if contract_spec is None or contract_spec.loader is None:
        raise ValueError("cannot load shared RawEmail contract")
    contract_module = importlib.util.module_from_spec(contract_spec)
    sys.modules[contract_spec.name] = contract_module
    contract_spec.loader.exec_module(contract_module)
    for email in emails:
        contract_module.RawEmail(**email)

    type_allowed = {"SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION", "EMI", "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER"}
    amount_regex = re.compile(r"(?i)(?:INR|Rs\.?|₹)\s*([\d,]+(?:\.\d{1,2})?)")
    supported_date = re.compile(r"(?i)(?<!\d)(\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Z]{3,9}\.?\s+\d{4})(?!\d)")
    amount_matches = date_matches = merchant_matches = 0
    for email_id, txn in txn_by_id.items():
        label, email = label_by_id[email_id], email_by_id[email_id]
        if txn["user_id"] != label["user_id"] or txn["direction"] not in {"CREDIT", "DEBIT"} or txn["currency"] != "INR":
            raise ValueError(f"transaction metadata mismatch: {email_id}")
        if not txn["amount_paise"].isdigit() or int(txn["amount_paise"]) <= 0:
            raise ValueError(f"amount_paise must be a positive integer: {email_id}")
        if txn["txn_type"] not in type_allowed:
            raise ValueError(f"unsupported transaction type: {email_id}")
        txn_day = date.fromisoformat(txn["txn_date"])
        if txn_day.isoformat() != txn["txn_date"] or txn["txn_date"] != email["received_at"]:
            raise ValueError(f"transaction date / received_at mismatch: {email_id}")
        visible = email["subject"] + "\n" + visible_text(email["body_text"])
        amounts = [int(Decimal(m.group(1).replace(",", "")) * 100) for m in amount_regex.finditer(visible)]
        if int(txn["amount_paise"]) not in amounts:
            raise ValueError(f"amount not represented in rendered content: {email_id}")
        amount_matches += 1
        date_values = [m.group(1) for m in supported_date.finditer(visible)]
        parses_to_target = False
        for raw in date_values:
            for fmt in DATE_FORMATS:
                try:
                    if datetime.strptime(raw, fmt).date().isoformat() == txn["txn_date"]:
                        parses_to_target = True
                        break
                except ValueError:
                    pass
            if parses_to_target:
                break
        if not parses_to_target:
            raise ValueError(f"rendered date is absent or outside email processing parser formats: {email_id}")
        date_matches += 1
        if txn["merchant_norm"].casefold() not in visible.casefold():
            raise ValueError(f"merchant not represented in rendered content: {email_id}")
        merchant_matches += 1
        lower = visible.casefold()
        type_ok = {
            "OTHER_INCOME": "received" in lower and any(cue in lower for cue in ("reward", "credit", "points")),
            "REFUND": "refund" in lower and "credited" in lower,
            "BILL": "bill" in lower and any(cue in lower for cue in ("paid", "debited")),
            "SUBSCRIPTION": any(cue in lower for cue in ("subscription", "membership")) and "debited" in lower,
            "PURCHASE": any(cue in lower for cue in ("purchase", "debited", "charged")),
        }
        if not type_ok.get(txn["txn_type"], False):
            raise ValueError(f"rendered wording does not support txn_type: {email_id}")
        if txn["direction"] == "CREDIT" and not any(cue in lower for cue in ("credited", "reward credit", "received")):
            raise ValueError(f"rendered wording does not support CREDIT: {email_id}")
        if txn["direction"] == "DEBIT" and not any(cue in lower for cue in ("debited", "paid", "charged")):
            raise ValueError(f"rendered wording does not support DEBIT: {email_id}")
        if label["sender_family_id"] != FAMILY_ID:
            raise ValueError(f"label family mismatch: {email_id}")

    negative_records = [email_by_id[x["email_id"]] for x in labels if x["is_transaction"] == "0"]
    negative_bodies = [re.sub(r"\s+", " ", visible_text(x["body_text"])).strip().casefold() for x in negative_records]
    exact_negative_duplicates = len(negative_bodies) - len(set(negative_bodies))
    if exact_negative_duplicates:
        raise ValueError(f"duplicate negative body count: {exact_negative_duplicates}")
    near_pairs = []
    for i, left in enumerate(negative_bodies):
        for j in range(i + 1, len(negative_bodies)):
            if SequenceMatcher(None, left, negative_bodies[j], autojunk=False).ratio() >= 0.92:
                near_pairs.append((i, j))
    if near_pairs:
        raise ValueError(f"near-duplicate negative body pairs at >=0.92: {len(near_pairs)}")

    manifest = json.loads((root / "provenance.json").read_text(encoding="utf-8"))
    if manifest.get("bundle_version") != "2.0.0" or manifest.get("generator_script_version") != SCRIPT_VERSION:
        raise ValueError("provenance version does not match generator")
    if manifest.get("generator_script") != "pipeline/financial_analytics/scripts/generate_stress_cirrus_ledger_v2.py":
        raise ValueError("provenance generator path mismatch")
    if manifest.get("scenario_specification_version") != "2.0.0" or not manifest.get("generated_at_utc"):
        raise ValueError("scenario provenance is incomplete")
    if manifest.get("email_count") != len(emails) or manifest.get("gt_email_count") != len(labels) or manifest.get("gt_transaction_count") != len(txns):
        raise ValueError("provenance counts disagree with files")
    for name in FILES[:3]:
        if manifest.get("file_sha256", {}).get(name) != sha256(root / name):
            raise ValueError(f"provenance hash mismatch: {name}")
    if canonical_bodies is not None:
        for label in labels:
            current = email_by_id[label["email_id"]]
            base = canonical_bodies[label["email_id"]]
            if label["noise_level"] == "clean" and current["body_text"] != base:
                raise ValueError("clean body was unexpectedly transformed")
            if label["noise_level"] == "moderate" and current["body_text"] == base:
                raise ValueError("moderate noise did not change rendered body")
            if label["noise_level"] == "heavy":
                if "<html>" not in current["body_text"].lower():
                    raise ValueError(f"heavy-noise body is missing HTML rendering: {label['email_id']}")
                if len(visible_text(current["body_text"])) >= len(base):
                    raise ValueError(f"heavy-noise body was not genuinely truncated: {label['email_id']}")

    repo = Path(__file__).resolve().parents[3]
    split_path = repo / "data" / "splits" / "e1_split_v2.csv"
    with split_path.open(encoding="utf-8-sig", newline="") as stream:
        protected_split = list(csv.DictReader(stream))
    frozen_path = repo / "data" / "email_processing" / "synthetic" / "stage5_v010_50_final" / "gt_emails.csv"
    with frozen_path.open(encoding="utf-8-sig", newline="") as stream:
        frozen_rows = list(csv.DictReader(stream))
    known_families = _load_email_families(repo)
    if FAMILY_ID in {x["sender_family_id"] for x in protected_split + frozen_rows}:
        raise ValueError("family collides with protected email processing family IDs")
    if set(label_by_id) & ({x["email_id"] for x in protected_split} | {x["email_id"] for x in frozen_rows}):
        raise ValueError("email ID collides with protected email processing IDs")
    if DOMAIN in {x["domain"].lower() for x in known_families.values()}:
        raise ValueError("sender domain collides with email processing registry")

    return {"passed": True, "email_count": len(emails), "transaction_emails": len(txns),
            "non_transaction_emails": len(labels) - len(txns), "families": 1,
            "noise_counts": dict(sorted(Counter(x["noise_level"] for x in labels).items())),
            "negative_exact_duplicates": exact_negative_duplicates, "negative_near_duplicate_pairs_at_0_92": len(near_pairs),
            "amount_matches": amount_matches, "date_matches": date_matches, "merchant_matches": merchant_matches,
            "family_id_collisions": 0, "email_id_collisions": 0, "domain_collisions": 0}


def package(root: Path, zip_path: Path, timestamp: str) -> None:
    stamp = datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(timezone.utc)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name in FILES:
            info = zipfile.ZipInfo(name, date_time=(stamp.year, stamp.month, stamp.day, stamp.hour, stamp.minute, stamp.second))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (root / name).read_bytes())


def check_repro(root: Path) -> dict:
    manifest = json.loads((root / "provenance.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="kubiq_analytics_v2_repro_") as temporary:
        temp_root = Path(temporary) / "bundle"
        temp_zip = Path(temporary) / "bundle.zip"
        generate(temp_root, int(manifest["seed"]), manifest["generated_at_utc"])
        package(temp_root, temp_zip, manifest["generated_at_utc"])
        file_mismatches = [name for name in FILES if (root / name).read_bytes() != (temp_root / name).read_bytes()]
        zip_path = root.with_suffix(".zip")
        zip_match = zip_path.is_file() and zip_path.read_bytes() == temp_zip.read_bytes()
    if file_mismatches or not zip_match:
        raise ValueError(f"reproducibility failed; bundle mismatches={file_mismatches}, zip_match={zip_match}")
    return {"reproduced_files": len(FILES), "file_mismatches": [], "zip_byte_identical": True}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--generated-at", help="UTC timestamp; omit to capture actual successful generation time")
    parser.add_argument("--zip", type=Path)
    parser.add_argument("--validate-only", action="store_true")
    parser.add_argument("--check-repro", action="store_true")
    args = parser.parse_args(argv)
    if args.validate_only and args.check_repro:
        parser.error("choose only one of --validate-only or --check-repro")
    if args.validate_only:
        result = validate(args.out)
        print(json.dumps(result, indent=2))
        return 0
    if args.check_repro:
        result = check_repro(args.out)
        print(json.dumps(result, indent=2))
        return 0
    timestamp = args.generated_at or datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
    if not timestamp.endswith("Z"):
        parser.error("--generated-at must be an ISO UTC timestamp ending in Z")
    manifest = generate(args.out, args.seed, timestamp)
    result = validate(args.out)
    print(json.dumps({**result, "generated_at_utc": timestamp,
                      "file_sha256": {n: sha256(args.out / n) for n in FILES}}, indent=2))
    if args.zip:
        package(args.out, args.zip, timestamp)
        with zipfile.ZipFile(args.zip) as archive:
            if sorted(archive.namelist()) != sorted(FILES) or any(archive.read(n) != (args.out / n).read_bytes() for n in FILES):
                raise ValueError("ZIP membership or source-byte check failed")
        print(json.dumps({"zip": str(args.zip), "sha256": sha256(args.zip), "members": list(FILES)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
