from pipeline.shared.contracts import ExtractedTxn, RawEmail

import backend.app.email_processing_adapter as adapter


def _email(message_id="synthetic-1", body="INR 125 debited at Sample Cafe on 2025-01-04"):
    return RawEmail(message_id, "alerts.synthetic.test", "2025-01-04", "Payment receipt", body)


def _extracted(message_id="synthetic-1"):
    return ExtractedTxn(
        email_id=message_id,
        direction="DEBIT",
        amount_paise=12500,
        currency="INR",
        txn_date="2025-01-04",
        merchant_raw="Sample Cafe",
        merchant_norm="SAMPLE CAFE",
        reference_id="ABC123456",
        extraction_confidence=1.0,
        snippet="transient sample text",
    )


def test_transaction_result_uses_shared_txn_defaults_and_requires_review(monkeypatch):
    monkeypatch.setattr(adapter, "classify_email", lambda email: (True, 0.93))
    monkeypatch.setattr(adapter, "extract_fields", lambda email: _extracted(email["message_id"]))

    result = adapter.process_raw_email(_email())

    assert result.outcome == "TRANSACTION"
    assert result.processing_status == "NEEDS_REVIEW"
    assert result.error_code == "CATEGORY_PENDING"
    assert result.transaction.email_id == "synthetic-1"
    assert result.transaction.amount_paise == 12500
    assert (result.transaction.category, result.transaction.txn_type) == ("Other", "OTHER")
    assert result.transaction.category_confidence == 0.0


def test_non_transaction_is_persistable_without_transaction(monkeypatch):
    monkeypatch.setattr(adapter, "classify_email", lambda email: (False, 0.08))
    monkeypatch.setattr(adapter, "extract_fields", lambda email: None)

    result = adapter.process_raw_email(_email())

    assert (result.outcome, result.processing_status, result.is_transaction) == ("NON_TRANSACTION", "COMPLETED", False)
    assert result.transaction is None
    assert result.error_code is None


def test_positive_classifier_without_extraction_is_incomplete(monkeypatch):
    monkeypatch.setattr(adapter, "classify_email", lambda email: (True, 0.81))
    monkeypatch.setattr(adapter, "extract_fields", lambda email: None)

    result = adapter.process_raw_email(_email())

    assert result.outcome == "INCOMPLETE_EXTRACTION"
    assert result.processing_status == "NEEDS_REVIEW"
    assert result.error_code == "EXTRACTION_INCOMPLETE"
    assert result.transaction is None


def test_negative_classifier_with_extraction_records_disagreement(monkeypatch):
    monkeypatch.setattr(adapter, "classify_email", lambda email: (False, 0.22))
    monkeypatch.setattr(adapter, "extract_fields", lambda email: _extracted(email["message_id"]))

    result = adapter.process_raw_email(_email())

    assert result.outcome == "DISAGREEMENT"
    assert result.processing_status == "NEEDS_REVIEW"
    assert result.error_code == "CLASSIFIER_EXTRACTOR_DISAGREEMENT"
    assert result.is_transaction is False
    assert result.transaction is None


def test_invalid_missing_extraction_fields_do_not_create_a_transaction(monkeypatch):
    monkeypatch.setattr(adapter, "classify_email", lambda email: (True, 0.8))
    monkeypatch.setattr(adapter, "extract_fields", lambda email: {"email_id": email["message_id"]})

    result = adapter.process_raw_email(_email())

    assert result.outcome == "INCOMPLETE_EXTRACTION"
    assert result.processing_status == "NEEDS_REVIEW"
    assert result.error_code == "INVALID_EXTRACTED_FIELDS"
    assert result.transaction is None


def test_classifier_and_extractor_failures_are_sanitized(monkeypatch, caplog):
    body = "SYNTHETIC_BODY_SHOULD_NOT_APPEAR_IN_LOGS"

    def classifier_failure(email):
        raise RuntimeError(body)

    monkeypatch.setattr(adapter, "classify_email", classifier_failure)
    failed_classifier = adapter.process_raw_email(_email(body=body))
    assert failed_classifier.processing_status == "FAILED"
    assert failed_classifier.error_code == "CLASSIFIER_FAILURE"
    assert body not in caplog.text

    monkeypatch.setattr(adapter, "classify_email", lambda email: (True, 0.9))

    def extractor_failure(email):
        raise RuntimeError(body)

    monkeypatch.setattr(adapter, "extract_fields", extractor_failure)
    failed_extractor = adapter.process_raw_email(_email(body=body))
    assert failed_extractor.processing_status == "FAILED"
    assert failed_extractor.error_code == "EXTRACTOR_FAILURE"
    assert body not in caplog.text


def test_invalid_classifier_output_fails_without_running_extractor(monkeypatch):
    monkeypatch.setattr(adapter, "classify_email", lambda email: (1, "not-a-score"))
    monkeypatch.setattr(adapter, "extract_fields", lambda email: (_ for _ in ()).throw(AssertionError("extractor must not run")))

    result = adapter.process_raw_email(_email())

    assert result.outcome == "FAILED"
    assert result.processing_status == "FAILED"
    assert result.error_code == "INVALID_CLASSIFIER_OUTPUT"
    assert result.is_transaction is None
