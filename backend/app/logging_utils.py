"""Redact OAuth codes/state and bearer credentials from application logs."""
from __future__ import annotations

import logging
import re

REDACTED = "[REDACTED]"

_SENSITIVE_PAIR = re.compile(
    r"(?i)\b(code|state|access_token|refresh_token|id_token|token|client_secret|code_verifier|code_challenge|password)=([^&\s\"'#]+)"
)
_BEARER = re.compile(r"(?i)\b(bearer\s+)([A-Za-z0-9._~+/=\-]{4,})")

LOGGER_NAMES = ("uvicorn.access", "uvicorn.error", "kubiq.api", "kubiq")


def redact_text(value: str) -> str:
    """Replace values of sensitive query/form parameters and bearer credentials."""
    if not value:
        return value
    value = _SENSITIVE_PAIR.sub(lambda match: f"{match.group(1)}={REDACTED}", value)
    return _BEARER.sub(lambda match: f"{match.group(1)}{REDACTED}", value)


class RedactingFilter(logging.Filter):
    """Scrubs a log record before any handler formats it."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_text(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(redact_text(item) if isinstance(item, str) else item for item in record.args)
        elif isinstance(record.args, dict):
            record.args = {
                key: redact_text(value) if isinstance(value, str) else value
                for key, value in record.args.items()
            }
        return True


def install_log_redaction(logger_names: tuple[str, ...] = LOGGER_NAMES) -> None:
    """Attach the redacting filter once per logger. Safe to call repeatedly."""
    for name in logger_names:
        logger = logging.getLogger(name)
        if getattr(logger, "_kubiq_redaction", False):
            continue
        logger.addFilter(RedactingFilter())
        logger._kubiq_redaction = True  # type: ignore[attr-defined]
    root = logging.getLogger()
    if not getattr(root, "_kubiq_redaction", False):
        root.addFilter(RedactingFilter())
        root._kubiq_redaction = True  # type: ignore[attr-defined]
