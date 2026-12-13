"""Shared data contracts for the email-processing and financial-analytics pipelines."""
from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import date
from typing import ClassVar, Optional


@dataclass
class RawEmail:
    message_id: str
    sender_domain: str
    received_at: str
    subject: str
    body_text: str


@dataclass
class ExtractedTxn(Mapping[str, object]):
    """Extracted transaction contract with a mapping-compatible view for E2."""

    email_id: str
    direction: str
    amount_paise: int
    currency: str
    txn_date: str
    merchant_raw: Optional[str]
    merchant_norm: Optional[str]
    reference_id: Optional[str]
    # Required float per contract; producers must document whether it is calibrated.
    extraction_confidence: float
    snippet: Optional[str] = None

    _FIELD_NAMES: ClassVar[tuple[str, ...]] = (
        "email_id", "direction", "amount_paise", "currency", "txn_date",
        "merchant_raw", "merchant_norm", "reference_id", "extraction_confidence",
        "snippet",
    )

    def __post_init__(self) -> None:
        required_strings = ("email_id", "direction", "currency", "txn_date")
        for name in required_strings:
            if not isinstance(getattr(self, name), str):
                raise TypeError(f"{name} must be str")
        if not self.email_id:
            raise ValueError("email_id must not be empty")
        if not isinstance(self.amount_paise, int) or isinstance(self.amount_paise, bool):
            raise TypeError("amount_paise must be int")
        for name in ("merchant_raw", "merchant_norm", "reference_id", "snippet"):
            value = getattr(self, name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{name} must be str or None")
        if isinstance(self.extraction_confidence, bool) or not isinstance(
            self.extraction_confidence, (int, float)
        ):
            raise TypeError("extraction_confidence must be float")
        object.__setattr__(self, "extraction_confidence", float(self.extraction_confidence))
        try:
            if date.fromisoformat(self.txn_date).isoformat() != self.txn_date:
                raise ValueError
        except ValueError as exc:
            raise ValueError("txn_date must use YYYY-MM-DD format") from exc

    def __getitem__(self, key: str) -> object:
        if key not in self._FIELD_NAMES:
            raise KeyError(key)
        return getattr(self, key)

    def __iter__(self) -> Iterator[str]:
        return iter(self._FIELD_NAMES)

    def __len__(self) -> int:
        return len(self._FIELD_NAMES)


@dataclass
class Txn(ExtractedTxn):
    category: str = "Other"
    txn_type: str = "OTHER"
    category_confidence: float = 0.0
