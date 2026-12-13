"""Patterns used by A1 to protect monetary amounts and dates losslessly."""
import re

_NUMBER = r"(?:\d{1,3}(?:,\d{2,3})+|\d+)(?:\.\d{1,2})?"
AMOUNT_RE = re.compile(
    rf"(?<![\w])(?:"
    rf"(?:Rs\.?|INR|₹)\s*{_NUMBER}(?:\s*(?:rupees|/-))?"
    rf"|{_NUMBER}\s*(?:rupees|/-)"
    rf")(?!\w)",
    re.IGNORECASE,
)

DATE_RE = re.compile(
    r"(?<!\d)(?:"
    r"\d{4}-\d{1,2}-\d{1,2}"  # ISO
    r"|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}"
    r"|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}"
    r"|\d{1,2}-[A-Za-z]{3,9}-\d{2,4}"
    r")(?!\d)",
    re.IGNORECASE,
)

# Each expression exposes the identifying value separately so redact_text can
# retain a cue (for example, "Ref No") while replacing only its value.
_EMAIL = re.compile(r"(?<![\w.+-])[A-Z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?(?:\.[A-Z0-9](?:[A-Z0-9-]*[A-Z0-9])?)+", re.I)
_UPI_HANDLES = r"(?:OK(?:BANK|SBI|HDFC(?:BANK)?|ICICI|AXIS|KOTAK|IDFC|YESBANK|PUNJABNATIONALBANK|BANKOFBARODA)|YBL|IBL|AXL|PAYTM|UPI|SBI|HDFCBANK|ICICIBANK|AXISBANK|KOTAK|IDFC|YESBANK|FBL|APL|IKWIK|FREECHARGE|BARODAMPAY)"
_UPI = re.compile(rf"(?<![\w.+-])[A-Z0-9._-]+@{_UPI_HANDLES}(?![\w.-])", re.I)
_URL = re.compile(r"(?i)(?:https?://|www\.)[^\s<>]+|(?<![@\w])(?:[a-z0-9-]+\.)+[a-z]{2,}(?::\d+)?(?:/[^\s<>]*)?(?:\?[^\s<>]*)?(?:#[^\s<>]*)?")
_PAN = re.compile(r"(?<![A-Z0-9])[A-Z]{5}\d{4}[A-Z](?![A-Z0-9])", re.I)
_GSTIN = re.compile(r"(?<![A-Z0-9])\d{2}[A-Z]{5}\d{4}[A-Z][A-Z0-9]Z[A-Z0-9](?![A-Z0-9])", re.I)
_AADHAAR = re.compile(r"(?<!\d)(?:\d{4}[ -]\d{4}[ -]\d{4}(?![ -]\d)|\d{12})(?!\d)", re.I)
_CARD = re.compile(r"(?i)(?:(?P<cue>\b(?:card\s+)?ending(?:\s+in)?\s*)(?P<value>\d{4})|(?<!\w)(?:[0-9](?:[ -]?\d){12,18}|X{4}[ -]?X{4}[ -]?X{4}[ -]?\d{4}|\*{4}[ -]?\d{4})(?!\w))")
_ACCOUNT = re.compile(r"(?i)(?:(?P<cue>\b(?:a/c(?:\s*(?:no\.?|number))?|acct\.?|account(?:\s+number|\s+no\.?)?)\s*[:#-]?\s*)(?P<value>(?:X{2,}|\*{2,})?\d{4,18})|(?<![A-Z0-9])(?:XX|X{4}|\*{2,})\d{4,18}(?!\d)|(?<!\d)(?:\d{9,11}|\d{13,18})(?!\d))")
_PHONE = re.compile(r"(?<!\w)(?:\+?91[ -]?)?(?:[6-9]\d{2,3}[ -]?\d{3,4}[ -]?\d{3,4}|[6-9]\d{4}[ -]?\d{5}|0\d{2,4}[ -]?\d{6,8})(?!\w)")
_REF = re.compile(r"(?i)(?:(?P<cue>\b(?:upi\s+)?ref(?:erence)?(?:\s+no\.?)?\b\s*[:#-]?\s*|\b(?:utr|txn\s+id|transaction\s+id|rrn|imps|neft)\s*[:#-]?\s*)(?P<value>[A-Z0-9]{6,22})|(?<!\d)\d{12}(?!\d))")
_ORDER = re.compile(r"(?i)(?P<cue>\b(?:order|odrer|oredr)(?:\s+(?:id|no\.?|reference|rfeerence|reefrence|refreence|refeernce|refernece|referecne|confirmed))?\s*[:#-]?\s*|\b(?:invoice|booking\s+id)\s*[:#-]?\s*)(?P<value>(?!(?:id|no\.?|reference|rfeerence|reefrence|refreence|refeernce|refernece|referecne|confirmed)\b)[A-Z0-9-]{5,24})")
_ID = re.compile(r"(?i)(?P<cue>\b(?:passport|driving\s+licen[cs]e|dl|voter\s+id)\s*[:#-]?\s*)(?P<value>[A-Z0-9-]{6,18})|(?<![A-Z0-9])(?:[A-PR-WY][1-9]\d{7}|[A-Z]{3}\d{7}|[A-Z]{2}\d{1,2}[A-Z]{1,3}\d{4})(?![A-Z0-9])")
_PIN = re.compile(r"(?i)(?P<cue>\b(?:pin(?:code)?\s*[:#-]?\s*|address\s*:[^\n]{0,100}?))(?P<value>\d{6})(?!\d)")

# Ordered per the email processing-4 A2 specification: specific identifiers precede generic runs.
PII_RULES = [
    ("EMAIL", _EMAIL, "<EMAIL>"),
    ("UPI_ID", _UPI, "<UPI_ID>"),
    ("URL", _URL, "<URL>"),
    ("PAN", _PAN, "<PAN>"),
    ("GSTIN", _GSTIN, "<GSTIN>"),
    ("AADHAAR", _AADHAAR, "<AADHAAR>"),
    ("CARD", _CARD, "<CARD>"),
    ("ACCOUNT", _ACCOUNT, "<ACCOUNT>"),
    ("PHONE", _PHONE, "<PHONE>"),
    ("REF", _REF, "<REF>"),
    ("ORDER_ID", _ORDER, "<ORDER_ID>"),
    ("ID", _ID, "<ID>"),
    ("PIN", _PIN, "<PIN>"),
]

NAME_CUES = re.compile(
    r"(?i)(?:(?P<cue>\b(?:dear|hi|hello|mr(?:s)?(?:\.|\b)|ms(?:\.|\b)|shri|smt\.?|dr\.?|name|beneficiary|payee|account holder|sent to|transferred to|received from|paid to)\s*[:,]?\s*)(?P<value>[A-Z][A-Z.'-]*(?:\s+[A-Z][A-Z.'-]*){0,3})|(?P<p2p_cue>\bto\s+)(?P<p2p_value>[A-Z][A-Z.'-]*(?:\s+[A-Z][A-Z.'-]*){0,3})(?=\s+via\s+UPI\b)|(?P<sign>\bRegards,\s*\n)(?P<signed>[A-Z][A-Z.'-]*(?:\s+[A-Z][A-Z.'-]*){0,2}))"
)
ADDRESS_LINE = re.compile(r"(?im)^(?P<cue>\s*(?:address|shipping to|delivered to|billing address)\s*:?\s*)(?P<value>[^\n]+)")
ADDRESS_SHAPE = re.compile(r"(?im)^(?P<value>[^\n]*(?:house|flat|road|street|nagar|sector)[^\n]*\b\d{6}\b[^\n]*)$")
BUSINESS_WORDS = re.compile(r"(?i)\b(?:PVT|LTD|LIMITED|BANK|STORE|MART|SERVICES|TECHNOLOGIES|FOODS|PAY|APP|CLUB|HUB|MARKET|TELECOM|INSURANCE|ENERGY|POWER|PHARMACY|TRAVELS|DELIVERY|RESTAURANT|ONLINE|SHOP)\b")
