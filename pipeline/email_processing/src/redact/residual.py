"""Residual privacy scan. Flags contain offsets and kinds, never matched text."""
from dataclasses import dataclass
import re

from .patterns import AMOUNT_RE, DATE_RE, BUSINESS_WORDS


@dataclass(frozen=True)
class Flag:
    kind: str
    start: int
    end: int
    severity: str


def scan(text: str, keep_merchants=()):
    flags = []
    protected = [m.span() for p in (AMOUNT_RE, DATE_RE) for m in p.finditer(text)]
    def covered(span):
        return any(a <= span[0] and span[1] <= b for a, b in protected)
    patterns = [
        ("LONG_DIGITS", re.compile(r"(?<!\d)\d{6,}(?!\d)")),
        ("AT_SIGN", re.compile(r"@")),
        ("URL", re.compile(r"(?i)https?://|\bwww\.")),
        ("PHONE_LIKE", re.compile(r"(?<!\w)(?:\+?91[ -]?)?[6-9](?:[ -]?\d){9}(?!\w)")),
        ("PAN", re.compile(r"(?i)(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])")),
        ("AADHAAR", re.compile(r"(?<!\d)(?:\d{12}|\d{4}[ -]\d{4}[ -]\d{4})(?!\d)")),
    ]
    for kind, pattern in patterns:
        for match in pattern.finditer(text):
            if not covered(match.span()):
                flags.append(Flag(kind, *match.span(), "HIGH"))
    keep = {x.casefold() for x in keep_merchants}
    for match in re.finditer(r"\b[A-Z][a-z]{2,}\s+[A-Z][a-z]{2,}\b", text):
        words = match.group().casefold()
        if words not in keep and not BUSINESS_WORDS.search(words):
            flags.append(Flag("POSSIBLE_NAME", *match.span(), "REVIEW"))
    for match in re.finditer(r"\b[A-Z]{3,}(?:\s+[A-Z]{3,}){1,2}\b", text):
        if match.group().casefold() not in keep and not BUSINESS_WORDS.search(match.group()):
            flags.append(Flag("ALL_CAPS_NAME", *match.span(), "REVIEW"))
    return sorted(flags, key=lambda f: (f.start, f.end, f.kind))
