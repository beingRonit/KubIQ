"""Request validation models for the Phase 1 API surface."""
from datetime import date, datetime
from typing import Literal
from pydantic import BaseModel, Field, field_validator, model_validator

SourceType = Literal["synthetic", "sample", "mbox", "gmail"]
Category = Literal["Groceries", "Food", "Travel", "Shopping", "Utilities", "Subscriptions", "EMI_Loan", "Health", "Other", "Transfer"]
TxnType = Literal["SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION", "EMI", "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER"]

class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    source_type: SourceType = "sample"

    @field_validator("name")
    @classmethod
    def non_blank_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("name must contain a non-whitespace character")
        return value.strip()

class SampleTransaction(BaseModel):
    source_message_id: str = Field(min_length=1, max_length=256)
    direction: Literal["CREDIT", "DEBIT"]
    amount_paise: int = Field(ge=0, le=9223372036854775807, strict=True)
    currency: str = Field(default="INR", min_length=3, max_length=3)
    txn_date: str
    merchant_raw: str | None = None
    merchant_norm: str | None = None
    reference_id: str | None = None
    category: Category
    txn_type: TxnType

    @field_validator("source_message_id")
    @classmethod
    def non_blank_message_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_message_id must not be blank")
        return value.strip()

    @field_validator("txn_date")
    @classmethod
    def valid_iso_date(cls, value: str) -> str:
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError as exc:
            raise ValueError("txn_date must be YYYY-MM-DD") from exc
        return value

    @field_validator("currency")
    @classmethod
    def uppercase_currency_code(cls, value: str) -> str:
        if len(value) != 3 or not value.isascii() or not value.isalpha() or value != value.upper():
            raise ValueError("currency must be a three-letter uppercase code")
        return value

class SampleEmail(BaseModel):
    message_id: str = Field(min_length=1, max_length=256)
    sender_domain: str = Field(min_length=1, max_length=255)
    received_at: str = Field(min_length=1, max_length=64)
    subject: str
    body_text: str

    @field_validator("message_id", "sender_domain")
    @classmethod
    def non_blank_identity(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("email identity fields must not be blank")
        return value.strip()

    @field_validator("received_at")
    @classmethod
    def valid_received_at(cls, value: str) -> str:
        try:
            datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError("received_at must be an ISO date or timestamp") from exc
        return value


class SampleImport(BaseModel):
    profile_id: int = Field(gt=0, strict=True)
    transactions: list[SampleTransaction] = Field(default_factory=list, max_length=10000)
    emails: list[SampleEmail] = Field(default_factory=list, max_length=10000)

    @model_validator(mode="after")
    def one_sample_mode(self):
        if self.transactions and self.emails:
            raise ValueError("provide either transactions or emails, not both")
        return self

class TransactionCorrection(BaseModel):
    category: Category | None = None
    txn_type: TxnType | None = None


class ChatQueryRequest(BaseModel):
    profile_id: int = Field(gt=0, strict=True)
    question: str = Field(min_length=1, max_length=500)
    from_date: str | None = Field(default=None, alias="from")
    to_date: str | None = Field(default=None, alias="to")

    model_config = {"populate_by_name": True}

    @field_validator("question")
    @classmethod
    def non_blank_question(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("question must not be blank")
        return value.strip()

    @field_validator("from_date", "to_date")
    @classmethod
    def valid_optional_iso_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError
        except ValueError as exc:
            raise ValueError("date bounds must use YYYY-MM-DD") from exc
        return value

    @model_validator(mode="after")
    def valid_date_order(self):
        if self.from_date and self.to_date and self.from_date > self.to_date:
            raise ValueError("from date must not be after to date")
        return self


class IngestionRunRetryRequest(BaseModel):
    profile_id: int = Field(gt=0, strict=True)
    emails: list[SampleEmail] = Field(default_factory=list, max_length=10000)
    force: bool = False


class LoginRequest(BaseModel):
    token: str = Field(min_length=1, max_length=4096)

    @field_validator("token")
    @classmethod
    def non_blank_token(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("token must not be blank")
        return value
