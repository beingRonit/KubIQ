"""Approved-sender, label, date, and security (OTP) filtering for Gmail messages.

Filtering happens in memory before email processing and before any database write. Disallowed
messages are counted in the ingestion run but their bodies are never persisted.
The OTP pattern is the same one used by the approved redaction pipeline so the
sample and Gmail paths cannot drift.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from email.utils import parseaddr

from pipeline.email_processing.src.redact.redact import _OTP_SKIP

from .gmail_client import GmailMessage

FILTER_CONFIG_MISSING = "FILTER_CONFIG_MISSING"
FILTERED_SENDER = "FILTERED_SENDER"
FILTERED_LABEL = "FILTERED_LABEL"
FILTERED_SECURITY = "FILTERED_SECURITY"
FILTERED_DATE = "FILTERED_DATE"


@dataclass(frozen=True)
class GmailFilterConfig:
    sender_allowlist: tuple[str, ...] = ()
    label_names: tuple[str, ...] = ()
    from_date: str | None = None
    allowed_label_ids: frozenset[str] = field(default_factory=frozenset)

    @property
    def has_config(self) -> bool:
        return bool(self.sender_allowlist or self.label_names)


@dataclass(frozen=True)
class FilterDecision:
    allowed: bool
    reason: str | None = None


def sender_address(value: str) -> str:
    return parseaddr(value or "")[1].strip().casefold()


def sender_domain(value: str) -> str:
    address = sender_address(value)
    return address.rsplit("@", 1)[-1] if "@" in address else ""


def is_sender_allowed(sender: str, allowlist: tuple[str, ...]) -> bool:
    address = sender_address(sender)
    if not address or "@" not in address:
        return False
    domain = address.rsplit("@", 1)[-1]
    for entry in allowlist:
        candidate = entry.strip().casefold().lstrip("@")
        if not candidate:
            continue
        if "@" in candidate:
            if address == candidate:
                return True
        elif domain == candidate or domain.endswith("." + candidate):
            return True
    return False


def is_security_email(subject: str, body: str) -> bool:
    return bool(_OTP_SKIP.search(f"{subject}\n{body}"))


def is_within_date_range(received_at: str, from_date: str | None) -> bool:
    if not from_date:
        return True
    try:
        received = datetime.fromisoformat(str(received_at).replace("Z", "+00:00")).date()
        return received >= date.fromisoformat(from_date)
    except (TypeError, ValueError):
        return False


def labels_allowed(label_ids: tuple[str, ...], allowed_label_ids: frozenset[str]) -> bool:
    return bool(set(label_ids) & allowed_label_ids)


def evaluate(message: GmailMessage, config: GmailFilterConfig) -> FilterDecision:
    if not config.has_config:
        return FilterDecision(False, FILTER_CONFIG_MISSING)
    if config.sender_allowlist and not is_sender_allowed(message.sender, config.sender_allowlist):
        return FilterDecision(False, FILTERED_SENDER)
    if config.label_names and not labels_allowed(message.label_ids, config.allowed_label_ids):
        return FilterDecision(False, FILTERED_LABEL)
    if is_security_email(message.subject, message.body_text):
        return FilterDecision(False, FILTERED_SECURITY)
    if not is_within_date_range(message.received_at, config.from_date):
        return FilterDecision(False, FILTERED_DATE)
    return FilterDecision(True, None)


def _query_value(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    if any(character.isspace() for character in value) or '"' in value:
        return '"' + value.replace('"', '\\"') + '"'
    return value


def build_search_query(config: GmailFilterConfig) -> str:
    """Build the Gmail search expression used for the initial sync."""
    parts: list[str] = []
    if config.sender_allowlist:
        clauses = " OR ".join(
            f"from:{quoted}" for value in config.sender_allowlist if (quoted := _query_value(value))
        )
        if clauses:
            parts.append(f"({clauses})")
    if config.label_names:
        clauses = " OR ".join(
            f"label:{quoted}" for value in config.label_names if (quoted := _query_value(value))
        )
        if clauses:
            parts.append(f"({clauses})")
    if config.from_date:
        parts.append("after:" + config.from_date.replace("-", "/"))
    return " ".join(parts)
