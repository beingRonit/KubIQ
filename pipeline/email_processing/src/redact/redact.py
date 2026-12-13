"""Lossless amount/date protection primitives for the A1 redaction step."""
from __future__ import annotations

from collections import Counter
import argparse
import csv
from datetime import date
import json
import re
import sys
import time
from pathlib import Path
from typing import Dict, Tuple

from .patterns import (AMOUNT_RE, DATE_RE, PII_RULES, NAME_CUES,
                       ADDRESS_LINE, ADDRESS_SHAPE, BUSINESS_WORDS)


def protect(text: str) -> Tuple[str, Dict[str, str]]:
    """Mask amounts and dates; balances are protected because extraction must distinguish them."""
    vault: Dict[str, str] = {}
    masked = text

    def mask_matches(pattern, prefix):
        nonlocal masked
        pieces = []
        cursor = 0
        index = 0
        for match in pattern.finditer(masked):
            pieces.append(masked[cursor:match.start()])
            token = f"\x00{prefix}{index}\x00"
            while token in masked or token in vault:
                index += 1
                token = f"\x00{prefix}{index}\x00"
            vault[token] = match.group(0)
            pieces.append(token)
            cursor = match.end()
            index += 1
        if cursor:
            pieces.append(masked[cursor:])
            masked = "".join(pieces)

    mask_matches(AMOUNT_RE, "A")
    mask_matches(DATE_RE, "D")
    return masked, vault


def unprotect(masked_text: str, vault: Dict[str, str]) -> str:
    """Restore every opaque token to the exact source substring."""
    restored = masked_text
    for token, original in vault.items():
        restored = restored.replace(token, original)
    return restored


def redact_text(text: str, keep_merchants=(), known_names=()) -> Tuple[str, Dict[str, int]]:
    """Protect amounts/dates, redact ordered structured identifiers, then restore protected values."""
    masked, vault = protect(text)
    counts = Counter()
    account_cue = re.compile(r"(?i)(?:a/c(?:\s*(?:no\.?|number))?|acct\.?|account(?:\s+number|\s+no\.?)?)\s*[:#-]?\s*$")
    reference_cue = re.compile(r"(?i)(?:\b(?:upi\s+)?ref(?:erence)?(?:\s+no\.?)?\b|\b(?:utr|txn\s+id|transaction\s+id|rrn|imps|neft)\b)\s*[:#-]?\s*$")
    card_cue = re.compile(r"(?i)\bcard\b")
    mobile_digits = re.compile(r"^(?:\+?91[ -]?)?[6-9](?:[ -]?\d){9}$")
    for name, pattern, placeholder in PII_RULES:
        def replace(match):
            before = masked[max(0, match.start() - 40):match.start()]
            raw = match.group(0)
            if name == "REF" and re.search(r"(?i)\b(?:order|odrer|oredr)\s+$", before):
                return raw
            if name == "CARD" and account_cue.search(before):
                return raw
            if name == "AADHAAR" and (reference_cue.search(before) or account_cue.search(before) or
                                       (card_cue.search(before) and re.search(r"\d{4}[ -]$", before))):
                return raw
            if name in ("ACCOUNT", "PHONE") and reference_cue.search(before):
                return raw
            if name == "ACCOUNT" and mobile_digits.fullmatch(raw):
                return raw
            value = match.groupdict().get("value")
            if value is None:
                value_start, value_end = 0, len(match.group(0))
            else:
                value_start, value_end = match.span("value")
                value_start -= match.start()
                value_end -= match.start()
            original = match.group(0)
            replacement = original[:value_start] + placeholder + original[value_end:]
            if name == "URL":
                protected_values = re.findall(r"\x00[AD]\d+\x00", original)
                if protected_values:
                    replacement += " " + " ".join(protected_values)
            counts[name] += 1
            return replacement
        masked = pattern.sub(replace, masked)
    keep = {value.strip().casefold() for value in keep_merchants if value.strip()}
    names = sorted({value.strip() for value in known_names if value.strip()}, key=len, reverse=True)
    for known in names:
        masked, n = re.subn(rf"(?i)(?<!\w){re.escape(known)}(?!\w)", "<NAME>", masked)
        counts["NAME"] += n

    def replace_address(match):
        counts["ADDRESS"] += 1
        value = match.group("value")
        protected_values = re.findall(r"\x00[AD]\d+\x00", value)
        suffix = " " + " ".join(protected_values) if protected_values else ""
        return match.group("cue") + "<ADDRESS>" + suffix
    masked = ADDRESS_LINE.sub(replace_address, masked)
    def replace_address_shape(match):
        counts["ADDRESS"] += 1
        protected_values = re.findall(r"\x00[AD]\d+\x00", match.group("value"))
        suffix = " " + " ".join(protected_values) if protected_values else ""
        return "<ADDRESS>" + suffix
    masked = ADDRESS_SHAPE.sub(replace_address_shape, masked)

    def replace_cued_name(match):
        value = match.groupdict().get("value") or match.groupdict().get("p2p_value") or match.groupdict().get("signed") or ""
        suffix = ""
        if re.search(r"(?i)\s+via\s+UPI$", value):
            value, suffix = re.subn(r"(?i)\s+via\s+UPI$", "", value)[0], " via UPI"
        if value.casefold() in keep or BUSINESS_WORDS.search(value):
            return match.group(0)
        cue = match.groupdict().get("cue") or match.groupdict().get("p2p_cue") or match.groupdict().get("sign") or ""
        counts["NAME"] += 1
        return cue + "<NAME>" + suffix
    masked = NAME_CUES.sub(replace_cued_name, masked)
    return unprotect(masked, vault), dict(counts)


def redact_email(email, owner=None, email_id=None, keep_merchants=(), known_names=()):
    """Return only the approved redacted email fields; never copy source headers."""
    subject, subject_counts = redact_text(str(email.get("subject", "")), keep_merchants, known_names)
    body, body_counts = redact_text(str(email.get("body_text", "")), keep_merchants, known_names)
    counts = Counter(subject_counts) + Counter(body_counts)
    result = {
        "sender_domain": str(email.get("sender_domain", "")),
        "received_at": _day(email.get("received_at", "")),
        "subject": subject,
        "body_text": body,
        "redaction_counts": {f"<{kind}>": count for kind, count in sorted(counts.items())},
    }
    if email_id is not None:
        result["email_id"] = email_id
    if owner is not None:
        result["owner"] = owner
    return result


_OTP_SKIP = re.compile(r"(?i)\b(?:otp|one[- ]time password|password reset|login alert|verification code|verify your account|one[- ]time passcode|authentication code)\b")


def _lines(path):
    return {x.strip() for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip() and not x.lstrip().startswith("#")} if path else set()


def _day(value):
    try:
        return date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        return ""


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--in", dest="input")
    for flag in ("out", "owner", "allowlist", "keep-merchants", "known-names", "report", "id-map", "review", "check"):
        ap.add_argument("--" + flag, dest=flag.replace("-", "_"))
    a = ap.parse_args(argv)
    from .readers import iter_emails
    from .residual import scan
    if a.check:
        high = False
        with Path(a.check).open(encoding="utf-8", errors="replace") as f:
            for line in f:
                row = json.loads(line); flags = scan(row.get("subject", "") + "\n" + row.get("body_text", ""))
                bykind = Counter(x.kind for x in flags)
                for kind, count in sorted(bykind.items()): print(f"{row.get('email_id','')}: {kind}={count}")
                high |= any(x.severity == "HIGH" for x in flags)
        print("DO NOT SHARE" if high else "CHECK PASS")
        return 2 if high else 0
    if not all((a.input, a.out, a.owner, a.allowlist)):
        ap.error("--in, --out, --owner and --allowlist are required")
    start = time.monotonic(); allow = {x.casefold() for x in _lines(a.allowlist)}
    keep, known = _lines(a.keep_merchants), _lines(a.known_names)
    seen = skipped_allow = skipped_otp = 0; records = []
    for order, raw in enumerate(iter_emails(a.input), 1):
        seen += 1
        if str(raw.get("sender_domain", "")).casefold() not in allow:
            skipped_allow += 1; continue
        subject, body = str(raw.get("subject", "")), str(raw.get("body_text", ""))
        if _OTP_SKIP.search(subject + "\n" + body):
            skipped_otp += 1; continue
        records.append((_day(raw.get("received_at", "")), order, raw, subject, body))
    records.sort(key=lambda x: (x[0], x[1])); result = []; idmap = []; ph = Counter(); high = review = 0
    for i, (day, _, raw, subject, body) in enumerate(records, 1):
        redacted = redact_email(raw, owner=a.owner, email_id=f"{a.owner}-{i:04d}", keep_merchants=keep, known_names=known)
        counts = Counter(redacted["redaction_counts"]); ph.update(counts)
        flags = scan(redacted["subject"] + "\n" + redacted["body_text"], keep)
        high += sum(x.severity == "HIGH" for x in flags); review += sum(x.severity == "REVIEW" for x in flags)
        eid = redacted["email_id"]
        redacted["received_at"] = day
        result.append(redacted)
        idmap.append((eid, raw.get("message_id", "")))
    out = Path(a.out); out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="\n") as f:
        for row in result: f.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    if a.id_map:
        with Path(a.id_map).open("w", encoding="utf-8", newline="") as f:
            w=csv.writer(f,lineterminator="\n");w.writerow(["email_id","original_message_id"]);w.writerows(idmap)
    report={"emails_seen":seen,"skipped_allowlist":skipped_allow,"skipped_otp":skipped_otp,"written":len(result),"placeholders_by_type":dict(sorted(ph.items())),"high_flags":high,"review_flags":review}
    if a.report: Path(a.report).write_text(json.dumps(report,sort_keys=True,indent=2)+"\n",encoding="utf-8")
    if a.review:
        def mark(value):
            flags=sorted((f for f in scan(value, keep) if f.severity=="REVIEW"),key=lambda f:f.start,reverse=True)
            for f in flags:value=value[:f.start]+"[[?]]"+value[f.start:f.end]+"[[?]]"+value[f.end:]
            return value
        Path(a.review).write_text("\n\n".join(f"{r['email_id']}\n{mark(r['subject'])}\n{mark(r['body_text'])}" for r in result),encoding="utf-8")
    print(json.dumps({**report,"elapsed_seconds":round(time.monotonic()-start,3)},sort_keys=True))
    if high: print("DO NOT SHARE"); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
