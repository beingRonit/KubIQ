
import re
import json
from pathlib import Path
from decimal import Decimal, InvalidOperation
from datetime import datetime
from pipeline.email_processing.src.contracts import ExtractedTxn

AMOUNT = re.compile(r'(?i)(?:INR|Rs\.?|₹)\s*([\d,]+(?:\.\d{1,2})?)(\s*lakh)?')

DATE = re.compile(
    r'(?i)(?<!\d)(\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|'
    r'\d{1,2}[-/][A-Z]{3}[-/]\d{2,4}|'
    r'\d{4}-\d{2}-\d{2}|'
    r'\d{1,2}\s+[A-Z]{3,9}\.?\s+\d{4})(?!\d)'
)

# Correct reference extraction:
# Supports Reference, Reference ID, Ref, UTR and Txn ID.
# Supports letters, digits, underscores and hyphens in reference values.
REF = re.compile(
    r'(?i)\b(?:reference|ref|utr|txn\s*id)\b\s*'
    r'(?:id\b\s*)?[:#-]?\s*'
    r'([A-Z0-9][A-Z0-9_-]{5,31})\b'
)

SENDER_BRANDS = json.loads(
    Path(__file__).with_name('sender_brands.json').read_text(encoding='utf8')
)


def normalise_merchant(raw):
    s = re.sub(
        r'(?i)\b(PVT\.?\s*LTD\.?|PRIVATE LIMITED|LIMITED|LTD)\b',
        '',
        str(raw)
    )
    s = re.sub(
        r'\b(?:UPI/)?[A-Z0-9._-]+@[A-Z0-9.-]+\b',
        '',
        s,
        flags=re.I
    )
    return re.sub(
        r'\s+',
        ' ',
        re.sub(r'[^A-Za-z0-9 &-]', ' ', s)
    ).strip().upper()


def _snippet(email):
    """Return the available subject/body text as one normalized plain-text field."""
    parts = [
        str(email.get(key, '') or '').strip()
        for key in ('subject', 'body_text')
    ]
    value = re.sub(
        r'\s+',
        ' ',
        ' '.join(part for part in parts if part)
    ).strip()
    return value or None


def extract_fields(email):
    text = ' '.join(
        str(email.get(key) or '')
        for key in ('subject', 'body_text')
    )

    if re.search(
        r'(?i)\b(payment|transaction)\s+(?:is\s+)?'
        r'(?:due|failed|declined|pending)\b|'
        r'\bbill\s+(?:is\s+)?due\b|\bstatement\b|'
        r'\b(?:offer|sale)\b',
        text
    ):
        return None

    m = AMOUNT.search(text)
    if not m:
        return None

    try:
        amount = int(
            Decimal(m.group(1).replace(',', '')) *
            (10000000 if m.group(2) else 100)
        )
    except InvalidOperation:
        return None

    if amount <= 0:
        return None

    is_transfer = bool(
        re.search(r'(?i)\btransfer(?:red)?\b', text)
    )

    if not re.search(
        r'(?i)\b(debit(?:ed)?|paid|payment|purchase|'
        r'charg(?:ed|e)|renewed|credit(?:ed)?|received|'
        r'refund|salary|transfer(?:red)?)\b',
        text
    ):
        return None

    if re.search(
        r'(?i)\b(not a purchase|between your (?:own )?accounts|own accounts)\b',
        text
    ):
        direction = 'DEBIT'

    elif (
        re.search(r'(?i)\b(credited|credit|received|refund|salary)\b', text)
        and not re.search(
            r'(?i)\b(debited|paid|charged|transfer(?:red)?)\b',
            text
        )
    ):
        direction = 'CREDIT'

    else:
        direction = 'DEBIT'

    day = None
    dm = DATE.search(text)

    if dm:
        raw = dm.group(1)

        for fmt in (
            '%Y-%m-%d',
            '%d-%m-%Y',
            '%d/%m/%Y',
            '%d-%m-%y',
            '%d/%m/%y',
            '%d-%b-%y',
            '%d/%b/%y',
            '%d %b %Y',
            '%d %B %Y',
            '%d %b. %Y'
        ):
            try:
                day = datetime.strptime(raw, fmt).date().isoformat()
                break
            except ValueError:
                pass

    if not day:
        try:
            day = datetime.fromisoformat(
                str(email.get('received_at', ''))[:10]
            ).date().isoformat()
        except ValueError:
            return None

    merchant = ''
    merchant_raw = None

    # Extract merchant while stopping before common transaction-status phrases.
    merchant_pattern = (
        r'(?i)\b(?:at|to|by|from)\s+'
        r'([A-Z][A-Za-z0-9 &.-]{2,40}?)'
        r'(?=\s+(?:was\s+)?'
        r'(?:successful|successfully|completed|processed|declined|failed)\b'
        r'|\s+(?:on|via|ref|for)\b|[.,]|$)'
    )

    mm = re.search(merchant_pattern, text)

    if mm:
        merchant_raw = mm.group(1).strip()
        merchant = normalise_merchant(merchant_raw)

    if not merchant:
        merchant = SENDER_BRANDS.get(
            str(email.get('sender_domain', '')).lower(),
            ''
        )
        merchant_raw = merchant or None

    email_id = email.get('email_id') or email.get('message_id')

    if not isinstance(email_id, str) or not email_id.strip():
        raise ValueError(
            'email_id or message_id is required to construct ExtractedTxn'
        )

    reference = REF.search(text)

    # This is a deterministic acceptance score for a successfully parsed record,
    # not a calibrated probability or measured extraction accuracy.
    return ExtractedTxn(
        email_id=email_id,
        direction=direction,
        amount_paise=amount,
        currency='INR',
        txn_date=day,
        merchant_raw=merchant_raw,
        merchant_norm=merchant or None,
        reference_id=reference.group(1) if reference else None,
        extraction_confidence=1.0,
        snippet=_snippet(email),
    )
