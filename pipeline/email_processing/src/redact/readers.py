"""Read only sender domain, received date, subject and body from local email exports."""
from email import policy
from email.header import decode_header, make_header
from email.parser import BytesParser
from email.utils import parseaddr, parsedate_to_datetime
import json
import mailbox
from pathlib import Path

from bs4 import BeautifulSoup


def _decode(value):
    try:
        return str(make_header(decode_header(value or "")))
    except (LookupError, UnicodeError, ValueError):
        return (value or "").encode("utf-8", errors="replace").decode("utf-8", errors="replace")


def _body(message):
    parts = message.walk() if message.is_multipart() else [message]
    plain, markup = [], []
    for part in parts:
        if part.is_multipart() or part.get_content_disposition() == "attachment" or part.get_filename():
            continue
        kind = part.get_content_type()
        if kind not in ("text/plain", "text/html"):
            continue
        try:
            content = part.get_content()
        except (LookupError, UnicodeError, KeyError, TypeError, AttributeError):
            content = (part.get_payload(decode=True) or b"").decode(part.get_content_charset() or "utf-8", errors="replace")
        (plain if kind == "text/plain" else markup).append(str(content))
    return "\n".join(plain) if plain else BeautifulSoup("\n".join(markup), "html.parser").get_text(" ", strip=True)


def _record(message, fallback):
    address = parseaddr(message.get("From", ""))[1]
    domain = address.rsplit("@", 1)[-1].lower() if "@" in address else ""
    try:
        day = parsedate_to_datetime(message.get("Date", "")).date().isoformat()
    except (TypeError, ValueError, OverflowError):
        day = ""
    return {"message_id": _decode(message.get("Message-ID", "")).strip() or fallback,
            "sender_domain": domain, "received_at": day,
            "subject": _decode(message.get("Subject", "")), "body_text": _body(message)}


def iter_emails(source):
    path = Path(source)
    if path.is_dir():
        for item in sorted(path.glob("*.eml"), key=lambda p: p.name.casefold()):
            with item.open("rb") as stream:
                yield _record(BytesParser(policy=policy.default).parse(stream), item.name)
    elif path.suffix.casefold() == ".mbox":
        factory = lambda stream: BytesParser(policy=policy.default).parse(stream)
        for i, message in enumerate(mailbox.mbox(path, factory=factory), 1):
            yield _record(message, f"mbox-{i:06d}")
    elif path.suffix.casefold() == ".jsonl":
        with path.open(encoding="utf-8", errors="replace") as stream:
            for line in stream:
                row = json.loads(line)
                yield {key: row.get(key, "") for key in ("message_id", "sender_domain", "received_at", "subject", "body_text")}
    else:
        raise ValueError("Expected .mbox, .jsonl or a directory containing .eml files")
