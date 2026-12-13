import json
from dataclasses import asdict, fields
from typing import Optional, get_type_hints

import pytest

from pipeline.email_processing.src.contracts import ExtractedTxn, RawEmail, Txn
from pipeline.email_processing.src.extract.fields import extract_fields


EXPECTED_EXTRACTED_FIELDS = [
    "email_id", "direction", "amount_paise", "currency", "txn_date",
    "merchant_raw", "merchant_norm", "reference_id", "extraction_confidence", "snippet",
]


def _txn(**overrides):
    values = {
        "email_id": "email-1",
        "direction": "DEBIT",
        "amount_paise": 12500,
        "currency": "INR",
        "txn_date": "2025-02-15",
        "merchant_raw": "Sample Mart",
        "merchant_norm": "SAMPLE MART",
        "reference_id": "REF123456",
        "extraction_confidence": 0.9,
    }
    values.update(overrides)
    return ExtractedTxn(**values)


def test_shared_contract_fields_and_txn_defaults_match_specification():
    assert [field.name for field in fields(ExtractedTxn)] == EXPECTED_EXTRACTED_FIELDS
    hints = get_type_hints(ExtractedTxn)
    assert hints["amount_paise"] is int
    assert hints["extraction_confidence"] is float
    assert hints["snippet"] == Optional[str]
    assert _txn().snippet is None
    raw = RawEmail("m1", "bank.example", "2025-02-15", "subject", "body")
    assert raw.message_id == "m1"
    transaction = Txn(**dict(_txn()))
    assert (transaction.category, transaction.txn_type, transaction.category_confidence) == (
        "Other", "OTHER", 0.0
    )
    serialized = json.dumps(asdict(transaction), sort_keys=True)
    assert '"amount_paise": 12500' in serialized
    assert '"snippet": null' in serialized


def test_optional_fields_accept_null_empty_and_populated_values():
    nulls = _txn(merchant_raw=None, merchant_norm=None, reference_id=None, snippet=None)
    assert nulls.merchant_raw is None and nulls.merchant_norm is None
    assert nulls.reference_id is None and nulls.snippet is None
    empty = _txn(merchant_raw="", merchant_norm="", reference_id="", snippet="")
    assert all(getattr(empty, name) == "" for name in (
        "merchant_raw", "merchant_norm", "reference_id", "snippet"
    ))
    populated = _txn(snippet="subject body")
    assert populated.merchant_raw == "Sample Mart"
    assert populated.merchant_norm == "SAMPLE MART"
    assert populated.reference_id == "REF123456"
    assert populated.snippet == "subject body"


def test_required_contract_fields_cannot_be_omitted():
    values = dict(_txn())
    for required in EXPECTED_EXTRACTED_FIELDS[:-1]:
        incomplete = dict(values)
        incomplete.pop(required)
        if required == "snippet":
            continue
        with pytest.raises(TypeError):
            ExtractedTxn(**incomplete)


@pytest.mark.parametrize("field,value,error", [
    ("email_id", None, TypeError),
    ("direction", 1, TypeError),
    ("amount_paise", "12500", TypeError),
    ("currency", None, TypeError),
    ("merchant_raw", 12, TypeError),
    ("merchant_norm", [], TypeError),
    ("reference_id", 123, TypeError),
    ("extraction_confidence", "high", TypeError),
    ("snippet", 10, TypeError),
    ("txn_date", "15-02-2025", ValueError),
])
def test_contract_rejects_invalid_field_types_and_date_format(field, value, error):
    with pytest.raises(error):
        _txn(**{field: value})


def test_e2_mapping_constructs_contract_object_and_preserves_mapping_access():
    result = extract_fields({
        "message_id": "email-42",
        "subject": "Payment successful",
        "body_text": "Rs 125 debited at Sample Mart on 15-02-2025 UTR: ABC1234567",
    })
    assert isinstance(result, ExtractedTxn)
    assert result.email_id == "email-42"
    assert result.direction == "DEBIT"
    assert result.amount_paise == 12500
    assert result.currency == "INR"
    assert result.txn_date == "2025-02-15"
    assert result.merchant_raw == "Sample Mart"
    assert result.merchant_norm == "SAMPLE MART"
    assert result.reference_id == "ABC1234567"
    assert result.extraction_confidence == 1.0  # deterministic acceptance indicator, not calibrated confidence
    assert result.snippet == "Payment successful Rs 125 debited at Sample Mart on 15-02-2025 UTR: ABC1234567"
    rebuilt = ExtractedTxn(**dict(result))
    assert rebuilt == result
    assert result["amount_paise"] == 12500
    assert result.get("snippet") == result.snippet
    assert json.loads(json.dumps(dict(result))) == dict(result)


def test_e2_mapping_requires_an_email_identifier_for_contract_construction():
    with pytest.raises(ValueError, match="email_id or message_id is required"):
        extract_fields({"subject": "Payment", "body_text": "Rs 125 debited on 15-02-2025"})
