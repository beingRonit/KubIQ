from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Series:
    merchant_norm: str
    period: str                 # WEEKLY | MONTHLY | QUARTERLY | ANNUAL
    typical_amount_paise: int
    txn_email_ids: list = field(default_factory=list)
    next_expected: Optional[str] = None
    status: str = "ACTIVE"      # ACTIVE | POSSIBLY_CANCELLED


@dataclass
class Anomaly:
    email_id: str
    kind: str                   # AMOUNT_SPIKE | NEW_MERCHANT | UNUSUAL_FREQUENCY | BILL_INCREASE
    score: float


@dataclass
class Forecast:
    month: str                  # YYYY-MM
    target: str                 # expense | net
    value_paise: int
    model: str


@dataclass
class Insight:
    kind: str
    text: str
    evidence_transaction_ids: list
