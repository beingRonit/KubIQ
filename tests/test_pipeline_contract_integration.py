import importlib.util
from dataclasses import fields
from pathlib import Path

from pipeline.email_processing.src.contracts import ExtractedTxn as EmailExtractedTxn
from pipeline.email_processing.src.extract.fields import extract_fields


def test_analytics_contract_accepts_email_extraction_with_snippet():
    analytics_contract_path = (
        Path(__file__).resolve().parents[1]
        / "pipeline"
        / "financial_analytics"
        / "src"
        / "contracts.py"
    )
    spec = importlib.util.spec_from_file_location("kubiq_analytics_contracts", analytics_contract_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    assert [field.name for field in fields(module.ExtractedTxn)] == [
        field.name for field in fields(EmailExtractedTxn)
    ]
    extracted = extract_fields({
        "message_id": "integration-email-1",
        "subject": "Payment successful",
        "body_text": "Rs 125 debited at Sample Mart on 15-02-2025",
    })
    assert isinstance(extracted, EmailExtractedTxn)

    analytics_txn = module.ExtractedTxn(**dict(extracted))
    assert analytics_txn.email_id == extracted.email_id
    assert analytics_txn.amount_paise == extracted.amount_paise
    assert analytics_txn.merchant_norm == extracted.merchant_norm
    assert analytics_txn.snippet == extracted.snippet
