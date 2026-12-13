import asyncio
import json

import httpx

from backend.app.config import Settings
from backend.app.main import create_app


class ASGIClient:
    """Small sync adapter around HTTPX ASGITransport; avoids incompatible Starlette TestClient."""
    def __init__(self, app):
        self.app = app

    def request(self, method, path, **kwargs):
        async def send():
            async with self.app.router.lifespan_context(self.app):
                async with httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://testserver") as client:
                    return await client.request(method, path, **kwargs)
        return asyncio.run(send())

    def get(self, path, **kwargs):
        return self.request("GET", path, **kwargs)

    def post(self, path, **kwargs):
        return self.request("POST", path, **kwargs)

    def patch(self, path, **kwargs):
        return self.request("PATCH", path, **kwargs)

    def delete(self, path, **kwargs):
        return self.request("DELETE", path, **kwargs)


def _transaction(source_id, *, amount=1299, category="Food", direction="DEBIT", txn_type="PURCHASE", date="2025-01-10", merchant="Cafe"):
    return {
        "source_message_id": source_id,
        "direction": direction,
        "amount_paise": amount,
        "currency": "INR",
        "txn_date": date,
        "merchant_raw": merchant,
        "merchant_norm": merchant.upper(),
        "reference_id": f"ref-{source_id}",
        "category": category,
        "txn_type": txn_type,
    }


def _email(message_id, subject, body, domain="alerts.synthetic.test"):
    return {
        "message_id": message_id,
        "sender_domain": domain,
        "received_at": "2025-01-04T09:30:00+05:30",
        "subject": subject,
        "body_text": body,
    }


def _client(tmp_path):
    settings = Settings(tmp_path / "db.sqlite3", tmp_path / "metrics.json", "admin-secret", {})
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    first = client.post("/api/v1/profiles", headers=admin, json={"name": "Profile one", "source_type": "sample"})
    second = client.post("/api/v1/profiles", headers=admin, json={"name": "Profile two", "source_type": "sample"})
    assert first.status_code == second.status_code == 201
    settings.profile_tokens.update({"profile-one": first.json()["id"], "profile-two": second.json()["id"]})
    return client, first.json()["id"], second.json()["id"], admin


def test_sample_import_is_idempotent_without_collapsing_same_day_records(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    records = [_transaction("mail-a"), _transaction("mail-b")]
    payload = {"profile_id": profile_id, "transactions": records}

    first = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert first.status_code == 201
    assert first.json()["transactions_created"] == 2
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    email_rows = conn.execute("SELECT source_message_id,body_text,processing_status,attempt_count,run_id FROM emails WHERE profile_id=? ORDER BY id", (profile_id,)).fetchall()
    assert len(email_rows) == 2
    assert all(row["body_text"] is None and row["processing_status"] == "COMPLETED" and row["run_id"] is not None for row in email_rows)
    assert tuple(conn.execute("SELECT emails_seen,transactions_created FROM ingestion_runs WHERE id=?", (first.json()["run_id"],)).fetchone()) == (2, 2)
    repeated = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert repeated.status_code == 201
    assert repeated.json()["transactions_created"] == 0
    assert client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["count"] == 2

    changed = {"profile_id": profile_id, "transactions": [_transaction("mail-a", amount=2000)]}
    conflict = client.post("/api/v1/import/sample", headers=headers, json=changed)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert conn.execute("SELECT COUNT(*) FROM ingestion_runs").fetchone()[0] == 2
    conn.close()


def test_profile_isolation_validation_and_error_envelope(tmp_path):
    client, profile_id, other_profile, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    assert client.get("/api/v1/transactions", headers=headers, params={"profile_id": other_profile}).status_code == 404
    invalid = client.post("/api/v1/import/sample", headers=headers, json={"profile_id": profile_id, "transactions": [{"source_message_id": "bad", "direction": "SIDEWAYS"}]})
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "INVALID_REQUEST"
    invalid_amount = client.post("/api/v1/import/sample", headers=headers, json={"profile_id": profile_id, "transactions": [_transaction("string-amount", amount="1299")]})
    assert invalid_amount.status_code == 422
    unauthenticated = client.get("/api/v1/profiles")
    assert unauthenticated.status_code == 401
    assert unauthenticated.json()["error"]["code"] == "UNAUTHORIZED"


def test_summary_corrections_refunds_transfers_and_duplicates(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    rows = [
        _transaction("salary", amount=10000, category="Other", direction="CREDIT", txn_type="SALARY"),
        _transaction("purchase", amount=5000, category="Food"),
        _transaction("refund", amount=1000, category="Food", direction="CREDIT", txn_type="REFUND"),
        _transaction("unlinked-refund", amount=500, category="Food", direction="CREDIT", txn_type="REFUND", merchant="Distant Retailer"),
        _transaction("transfer", amount=7000, category="Transfer", direction="CREDIT", txn_type="SELF_TRANSFER"),
    ]
    # Add the records first; link a refund to the purchase using persisted internal IDs.
    assert client.post("/api/v1/import/sample", headers=headers, json={"profile_id": profile_id, "transactions": rows}).status_code == 201
    txns = client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"]
    by_ref = {item["reference_id"]: item for item in txns}
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        conn.execute("UPDATE transactions SET linked_txn_id=? WHERE id=?", (by_ref["ref-purchase"]["id"], by_ref["ref-refund"]["id"]))
        conn.execute("INSERT INTO transactions(profile_id,direction,amount_paise,currency,txn_date,category,txn_type,is_primary,counts_in_totals) VALUES (?,?,?,?,?,?,?,?,?)", (profile_id,"DEBIT",5000,"INR","2025-01-11","Food","PURCHASE",0,0))
    finally:
        conn.close()

    result = client.get("/api/v1/summary", headers=headers, params={"profile_id": profile_id, "month": "2025-01"})
    assert result.status_code == 200
    body = result.json()
    assert body["income_paise"] == 10000
    assert body["expense_paise"] == 4000
    assert body["net_paise"] == 6000
    assert body["refunds_unlinked_paise"] == 500
    assert body["by_category"] == [{"category": "Food", "expense_paise": 4000}]
    assert body["excluded"]["transfers"] == 1
    assert body["excluded"]["duplicates"] == 1


def test_correction_metrics_disabled_import_and_profile_deletion(tmp_path):
    client, profile_id, other_profile, admin = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    other_headers = {"Authorization": "Bearer profile-two"}
    assert client.post("/api/v1/import/sample", headers=headers, json={"profile_id": profile_id, "transactions": [_transaction("one")] }).status_code == 201
    assert client.post("/api/v1/import/sample", headers=other_headers, json={"profile_id": other_profile, "transactions": [_transaction("other")] }).status_code == 201
    transaction = client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"][0]
    corrected = client.patch(f"/api/v1/transactions/{transaction['id']}", headers=headers, params={"profile_id": profile_id}, json={"category": "Shopping"})
    assert corrected.status_code == 200 and corrected.json()["category"] == "Shopping"
    assert isinstance(corrected.json()["user_corrected"], bool) and corrected.json()["user_corrected"]
    disabled = client.post("/api/v1/import/gmail", headers=headers, json={"profile_id": profile_id})
    assert disabled.status_code == 501
    assert client.post("/api/v1/import/mbox", headers=headers).status_code == 501
    deleted = client.delete(f"/api/v1/profiles/{profile_id}/data", headers=headers)
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).status_code == 404
    remaining = client.get("/api/v1/profiles", headers={"Authorization": "Bearer profile-two"}).json()["items"]
    assert len(remaining) == 1 and remaining[0]["id"] == other_profile
    assert client.get("/api/v1/transactions", headers=other_headers, params={"profile_id": other_profile}).json()["count"] == 1


def test_analytics_routes_and_csv_are_profile_scoped(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    assert client.post("/api/v1/import/sample", headers=headers, json={"profile_id": profile_id, "transactions": [_transaction("one")] }).status_code == 201
    for route in ("recurring", "anomalies", "forecast", "insights", "analytics"):
        response = client.get(f"/api/v1/{route}", headers=headers, params={"profile_id": profile_id})
        assert response.status_code == 200
        assert response.json()["profile_id"] == profile_id
    csv_response = client.get("/api/v1/export/transactions.csv", headers=headers, params={"profile_id": profile_id})
    assert csv_response.status_code == 200
    assert "text/csv" in csv_response.headers["content-type"]
    assert "amount_paise" in csv_response.text and "1299" in csv_response.text


def test_analytics_analytics_are_computed_persisted_and_replaced_without_duplicates(tmp_path):
    client, profile_id, other_profile, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    other_headers = {"Authorization": "Bearer profile-two"}
    assert client.get("/api/v1/analytics", params={"profile_id": profile_id}).status_code == 401
    assert client.get("/api/v1/analytics", headers=headers,
                      params={"profile_id": other_profile}).status_code == 404
    rows = [
        _transaction(f"stream-{month}", amount=1299, category="Subscriptions", txn_type="SUBSCRIPTION",
                     date=f"2025-{month:02d}-10", merchant="Cloud Stream")
        for month in (1, 2, 3)
    ]
    assert client.post("/api/v1/import/sample", headers=headers,
                       json={"profile_id": profile_id, "transactions": rows}).status_code == 201
    other_rows = [
        _transaction(f"other-stream-{month}", amount=2499, category="Subscriptions", txn_type="SUBSCRIPTION",
                     date=f"2025-{month:02d}-11", merchant="Other Profile Stream")
        for month in (1, 2, 3)
    ]
    assert client.post("/api/v1/import/sample", headers=other_headers,
                       json={"profile_id": other_profile, "transactions": other_rows}).status_code == 201

    first = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    second = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    assert first.status_code == second.status_code == 200
    assert len(first.json()["recurring"]) == len(second.json()["recurring"]) == 1
    assert first.json()["recurring"][0]["period_type"] == "MONTHLY"
    assert first.json()["recurring"][0]["occurrences"] == 3
    assert len(first.json()["forecasts"]) == 6
    assert all(item["predicted_paise"] >= 0 for item in first.json()["forecasts"] if item["metric"] == "EXPENSE")
    assert all(item["profile_id"] == profile_id for item in first.json()["recurring"])

    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM recurring_series WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
        series_id = conn.execute("SELECT id FROM recurring_series WHERE profile_id=?", (profile_id,)).fetchone()[0]
        assert conn.execute("SELECT COUNT(*) FROM recurring_members WHERE series_id=?", (series_id,)).fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM forecasts WHERE profile_id=?", (profile_id,)).fetchone()[0] == 6
        assert conn.execute("SELECT COUNT(*) FROM dedup_groups WHERE profile_id=?", (profile_id,)).fetchone()[0] == 3
        assert conn.execute("SELECT COUNT(*) FROM recurring_series WHERE profile_id=? AND merchant_norm='OTHER PROFILE STREAM'", (profile_id,)).fetchone()[0] == 0
    finally:
        conn.close()


def test_analytics_recomputes_after_correction_and_applies_date_bounds(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    items = [
        _transaction("jan", amount=1000, category="Food", date="2025-01-15", merchant="Cafe"),
        _transaction("feb", amount=2000, category="Food", date="2025-02-15", merchant="Cafe"),
    ]
    assert client.post("/api/v1/import/sample", headers=headers,
                       json={"profile_id": profile_id, "transactions": items}).status_code == 201
    transactions = client.get("/api/v1/transactions", headers=headers,
                              params={"profile_id": profile_id}).json()["items"]
    feb = next(item for item in transactions if item["reference_id"] == "ref-feb")
    correction = client.patch(f"/api/v1/transactions/{feb['id']}", headers=headers,
                              params={"profile_id": profile_id}, json={"category": "Utilities"})
    assert correction.status_code == 200
    refreshed = client.get("/api/v1/analytics", headers=headers,
                           params={"profile_id": profile_id, "from": "2025-02-01", "to": "2025-02-28"})
    assert refreshed.status_code == 200
    assert refreshed.json()["range"] == {"from": "2025-02-01", "to": "2025-02-28"}
    assert len(refreshed.json()["forecasts"]) == 6
    assert {item["target_month"] for item in refreshed.json()["forecasts"]} == {"2025-03", "2025-04", "2025-05"}
    summary = client.get("/api/v1/summary", headers=headers,
                         params={"profile_id": profile_id, "month": "2025-02"})
    assert summary.json()["by_category"] == [{"category": "Utilities", "expense_paise": 2000}]
    assert client.get("/api/v1/analytics", headers=headers,
                      params={"profile_id": profile_id, "from": "2025-03-01", "to": "2025-02-01"}).status_code == 400


def test_analytics_empty_and_optional_merchant_inputs_are_safe(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    empty = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    assert empty.status_code == 200
    assert empty.json()["recurring"] == empty.json()["anomalies"] == empty.json()["forecasts"] == empty.json()["insights"] == []

    record = _transaction("no-merchant", amount=1299, category="Other")
    record["merchant_raw"] = None
    record["merchant_norm"] = None
    imported = client.post("/api/v1/import/sample", headers=headers,
                           json={"profile_id": profile_id, "transactions": [record]})
    assert imported.status_code == 201
    result = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    assert result.status_code == 200
    assert result.json()["profile_id"] == profile_id


def test_analytics_rejects_unsupported_currency_without_partial_import(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    record = _transaction("usd", amount=1299)
    record["currency"] = "USD"
    response = client.post("/api/v1/import/sample", headers=headers,
                          json={"profile_id": profile_id, "transactions": [record]})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_CURRENCY"
    assert client.get("/api/v1/transactions", headers=headers,
                      params={"profile_id": profile_id}).json()["count"] == 0


def test_analytics_dedup_disables_fuzzy_cross_source_fallback_without_source_kind_evidence(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    rows = [
        _transaction("source-a", amount=5000, category="Food", date="2025-01-10", merchant="Cafe Coffee"),
        _transaction("source-b", amount=5000, category="Food", date="2025-01-11", merchant="Cafe Coffees"),
    ]
    rows[0]["reference_id"] = rows[1]["reference_id"] = None
    imported = client.post("/api/v1/import/sample", headers=headers,
                           json={"profile_id": profile_id, "transactions": rows})
    assert imported.status_code == 201
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        group_ids = [row[0] for row in conn.execute(
            "SELECT dedup_group_id FROM transactions WHERE profile_id=? ORDER BY id", (profile_id,)
        )]
        assert len(group_ids) == 2 and group_ids[0] != group_ids[1]
    finally:
        conn.close()


def test_analytics_reference_namespace_prevents_cross_domain_false_merge(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    rows = [
        _transaction("issuer-a", amount=5000, category="Food", date="2025-01-10", merchant="Cafe One"),
        _transaction("issuer-b", amount=5000, category="Food", date="2025-01-10", merchant="Cafe Two"),
    ]
    rows[0]["reference_id"] = rows[1]["reference_id"] = "same-issuer-local-ref"
    assert client.post("/api/v1/import/sample", headers=headers,
                       json={"profile_id": profile_id, "transactions": rows}).status_code == 201
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        email_ids = [row[0] for row in conn.execute(
            "SELECT email_id FROM transactions WHERE profile_id=? ORDER BY id", (profile_id,)
        )]
        conn.execute("UPDATE emails SET sender_domain='bank-a.synthetic.test' WHERE id=?", (email_ids[0],))
        conn.execute("UPDATE emails SET sender_domain='merchant-b.synthetic.test' WHERE id=?", (email_ids[1],))
    finally:
        conn.close()
    refreshed = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    assert refreshed.status_code == 200
    conn = connect(client.app.state.settings.database_path)
    try:
        group_ids = [row[0] for row in conn.execute(
            "SELECT dedup_group_id FROM transactions WHERE profile_id=? ORDER BY id", (profile_id,)
        )]
        assert group_ids[0] != group_ids[1]
    finally:
        conn.close()


def test_analytics_persists_bill_anomaly_and_resolvable_insight_evidence(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    bills = [
        _transaction("bill-jan", amount=1000, category="Utilities", txn_type="BILL",
                     date="2025-01-10", merchant="Metro Power"),
        _transaction("bill-feb", amount=1100, category="Utilities", txn_type="BILL",
                     date="2025-02-10", merchant="Metro Power"),
        _transaction("bill-mar", amount=900, category="Utilities", txn_type="BILL",
                     date="2025-03-10", merchant="Metro Power"),
        _transaction("bill-apr", amount=1400, category="Utilities", txn_type="BILL",
                     date="2025-04-10", merchant="Metro Power"),
    ]
    imported = client.post("/api/v1/import/sample", headers=headers,
                           json={"profile_id": profile_id, "transactions": bills})
    assert imported.status_code == 201
    result = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    assert result.status_code == 200
    anomaly = next(item for item in result.json()["anomalies"] if item["anomaly_type"] == "BILL_INCREASE")
    assert anomaly["profile_id"] == profile_id
    assert anomaly["transaction_id"] is not None
    assert anomaly["method"] == "ANOMALY_DETECTION"

    insight = next(item for item in result.json()["insights"] if item["kind"] == "BILL_INCREASE")
    assert len(insight["evidence_transaction_ids"]) == 4
    transaction_ids = {row["id"] for row in client.get(
        "/api/v1/transactions", headers=headers, params={"profile_id": profile_id}
    ).json()["items"]}
    assert anomaly["transaction_id"] in transaction_ids
    assert set(insight["evidence_transaction_ids"]) <= transaction_ids

    repeated = client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id})
    assert len([item for item in repeated.json()["anomalies"] if item["anomaly_type"] == "BILL_INCREASE"]) == 1
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM anomalies WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM insights WHERE profile_id=?", (profile_id,)).fetchone()[0] == 1
    finally:
        conn.close()


def test_health_and_database_errors_use_safe_responses(tmp_path):
    client, _, _, admin = _client(tmp_path)
    assert client.get("/health").json() == {"status": "ok"}
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        conn.execute(
            """CREATE TRIGGER reject_profile BEFORE INSERT ON profiles
               BEGIN SELECT RAISE(ABORT, 'private database detail'); END"""
        )
    finally:
        conn.close()
    response = client.post("/api/v1/profiles", headers=admin, json={"name": "Blocked"})
    assert response.status_code == 409
    assert response.json() == {"error": {"code": "CONFLICT", "message": "The requested record conflicts with stored data."}}
    assert "private database detail" not in response.text


def test_sample_email_runs_actual_email_processing_and_persists_only_metadata_and_fields(tmp_path, monkeypatch):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    body_text = "INR 125.00 debited at Sample Cafe on 2025-01-04 Ref: ABCD123456"
    payload = {
        "profile_id": profile_id,
        "emails": [_email("m1-real-inference", "Payment successful", body_text)],
    }
    response = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "COMPLETED"
    assert body["transactions_created"] == 1
    assert body["results"][0]["outcome"] == "TRANSACTION"
    assert body["results"][0]["processing_status"] == "COMPLETED"
    assert body["results"][0]["error_code"] is None

    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        email_row = conn.execute("SELECT * FROM emails WHERE profile_id=?", (profile_id,)).fetchone()
        txn = conn.execute("SELECT * FROM transactions WHERE profile_id=?", (profile_id,)).fetchone()
        assert email_row["is_transaction"] == 1
        assert email_row["processing_status"] == "COMPLETED"
        assert email_row["attempt_count"] == 1
        assert email_row["body_text"] is None
        assert body_text not in str(dict(email_row))
        assert txn["amount_paise"] == 12500 and txn["txn_date"] == "2025-01-04"
        assert txn["direction"] == "DEBIT" and txn["merchant_norm"] == "SAMPLE CAFE"
        assert txn["category"] in {"Groceries", "Food", "Travel", "Shopping", "Utilities", "Subscriptions", "EMI_Loan", "Health", "Other", "Transfer"}
        assert txn["txn_type"] in {"SALARY", "OTHER_INCOME", "PURCHASE", "BILL", "SUBSCRIPTION", "EMI", "REFUND", "P2P_TRANSFER", "SELF_TRANSFER", "OTHER"}
        assert isinstance(txn["category_confidence"], float)
        assert txn["counts_in_totals"] in (0, 1)
        assert body_text not in str(dict(txn))
    finally:
        conn.close()
    summary = client.get("/api/v1/summary", headers=headers, params={"profile_id": profile_id, "month": "2025-01"})
    assert summary.json()["expense_paise"] == 12500
    assert summary.json()["excluded"]["pending_review"] == 0
    assert summary.json()["excluded"]["duplicates"] == 0

    # An exact replay is skipped without invoking the classifier a second time.
    import backend.app.main as api_module
    monkeypatch.setattr(api_module, "process_raw_email", lambda email: (_ for _ in ()).throw(AssertionError("inference should be skipped")))
    duplicate = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert duplicate.status_code == 201
    assert duplicate.json()["results"][0]["outcome"] == "SKIPPED_DUPLICATE"
    assert duplicate.json()["duplicates_skipped"] == 1


def test_sample_email_nontransaction_and_changed_content_conflict(tmp_path, monkeypatch):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    payload = {"profile_id": profile_id, "emails": [_email("promo-1", "Weekend sale 20% off", "Shop now at Synthetic Store", "offers.synthetic.test")]}
    response = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert response.status_code == 201
    assert response.json()["status"] == "COMPLETED"
    assert response.json()["results"][0]["outcome"] == "NON_TRANSACTION"
    assert response.json()["transactions_created"] == 0

    changed = {"profile_id": profile_id, "emails": [_email("promo-1", "Weekend sale 20% off", "Changed offer content", "offers.synthetic.test")]}
    conflict = client.post("/api/v1/import/sample", headers=headers, json=changed)
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    assert conflict.json()["error"]["message"] == "This source_message_id was already imported with different content."


def test_email_nlp_failure_is_saved_as_failed_and_same_content_can_retry(tmp_path, monkeypatch):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    payload = {"profile_id": profile_id, "emails": [_email("retry-1", "Payment successful", "INR 125 debited at Sample Cafe on 2025-01-04")]}
    import backend.app.main as api_module
    from backend.app.email_processing_adapter import EmailProcessingResult
    monkeypatch.setattr(api_module, "process_raw_email", lambda email: EmailProcessingResult("FAILED", "FAILED", None, None, error_code="CLASSIFIER_FAILURE"))
    failed = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert failed.status_code == 201
    assert failed.json()["status"] == "PARTIAL"
    assert failed.json()["results"][0]["outcome"] == "FAILED"

    monkeypatch.setattr(api_module, "process_raw_email", lambda email: EmailProcessingResult("NON_TRANSACTION", "COMPLETED", False, 0.1))
    retried = client.post("/api/v1/import/sample", headers=headers, json=payload)
    assert retried.status_code == 201
    assert retried.json()["results"][0]["outcome"] == "NON_TRANSACTION"
    conn = __import__("backend.app.database", fromlist=["connect"]).connect(client.app.state.settings.database_path)
    try:
        row = conn.execute("SELECT processing_status,attempt_count,last_error_code FROM emails WHERE source_message_id='retry-1'").fetchone()
        assert tuple(row) == ("COMPLETED", 2, None)
    finally:
        conn.close()


def test_email_persistence_failure_rolls_back_run_and_email(tmp_path, monkeypatch):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    from backend.app.database import connect
    from backend.app.email_processing_adapter import EmailProcessingResult
    from pipeline.shared.contracts import ExtractedTxn, Txn
    import backend.app.main as api_module
    email = _email("atomic-1", "Payment successful", "INR 125 debited at Sample Cafe on 2025-01-04")
    extracted = ExtractedTxn("atomic-1", "DEBIT", 12500, "INR", "2025-01-04", "Sample Cafe", "SAMPLE CAFE", None, 1.0)
    txn = Txn(**dict(extracted))
    monkeypatch.setattr(api_module, "process_raw_email", lambda value: EmailProcessingResult("TRANSACTION", "NEEDS_REVIEW", True, 0.9, txn, "CATEGORY_PENDING"))
    conn = connect(client.app.state.settings.database_path)
    try:
        conn.execute("""CREATE TRIGGER reject_txn BEFORE INSERT ON transactions
                        BEGIN SELECT RAISE(ABORT, 'synthetic persistence failure'); END""")
    finally:
        conn.close()
    response = client.post("/api/v1/import/sample", headers=headers, json={"profile_id": profile_id, "emails": [email]})
    assert response.status_code == 409
    conn = connect(client.app.state.settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM emails WHERE source_message_id='atomic-1'").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM ingestion_runs WHERE profile_id=?", (profile_id,)).fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM transactions WHERE profile_id=?", (profile_id,)).fetchone()[0] == 0
    finally:
        conn.close()


def test_email_pipeline_rejects_non_sample_profile_before_inference(tmp_path, monkeypatch):
    client, _, _, admin = _client(tmp_path)
    profile = client.post("/api/v1/profiles", headers=admin, json={"name": "No email processing", "source_type": "mbox"})
    assert profile.status_code == 201
    import backend.app.main as api_module
    monkeypatch.setattr(api_module, "process_raw_email", lambda email: (_ for _ in ()).throw(AssertionError("must reject before NLP")))
    response = client.post(
        "/api/v1/import/sample",
        headers=admin,
        json={"profile_id": profile.json()["id"], "emails": [_email("blocked-1", "Payment", "Rs 10 debited")]},
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "INVALID_SOURCE"


def test_metrics_endpoint_reads_canonical_configured_file_and_handles_bad_json(tmp_path):
    client, _, _, _ = _client(tmp_path)
    metrics_path = client.app.state.settings.metrics_path
    metrics_path.write_text(json.dumps({"E1": {"macro_f1": 0.75}}), encoding="utf-8")
    assert client.get("/api/v1/metrics").json() == {"E1": {"macro_f1": 0.75}}
    metrics_path.write_text("[]", encoding="utf-8")
    invalid = client.get("/api/v1/metrics")
    assert invalid.status_code == 500
    assert invalid.json()["error"]["code"] == "INVALID_METRICS"


def test_analytics_links_refunds_automatically_and_offsets_summary_category(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    rows = [
        _transaction("buy-1", amount=5000, category="Food", direction="DEBIT", txn_type="PURCHASE",
                     date="2025-01-10", merchant="Fresh Market"),
        _transaction("ref-1", amount=1500, category="Other", direction="CREDIT", txn_type="REFUND",
                     date="2025-01-14", merchant="Fresh Market"),
        _transaction("ref-unlinked", amount=400, category="Other", direction="CREDIT", txn_type="REFUND",
                     date="2025-01-15", merchant="Unknown Store"),
    ]
    imported = client.post("/api/v1/import/sample", headers=headers,
                           json={"profile_id": profile_id, "transactions": rows})
    assert imported.status_code == 201

    txns = client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"]
    by_ref = {item["reference_id"]: item for item in txns}
    assert by_ref["ref-ref-1"]["linked_txn_id"] == by_ref["ref-buy-1"]["id"]
    assert by_ref["ref-ref-1"]["category"] == "Food"
    assert by_ref["ref-ref-unlinked"]["linked_txn_id"] is None

    summary = client.get("/api/v1/summary", headers=headers, params={"profile_id": profile_id, "month": "2025-01"})
    assert summary.status_code == 200
    body = summary.json()
    assert body["expense_paise"] == 3500
    assert body["refunds_unlinked_paise"] == 400
    assert body["by_category"] == [{"category": "Food", "expense_paise": 3500}]


def test_analytics_same_domain_reference_dedup_marks_secondary_out_of_totals(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    rows = [
        _transaction("dup-1", amount=2500, category="Food", date="2025-01-10", merchant="Cafe"),
        _transaction("dup-2", amount=2500, category="Food", date="2025-01-10", merchant="Cafe"),
    ]
    rows[0]["reference_id"] = rows[1]["reference_id"] = "shared-same-domain-ref"
    imported = client.post("/api/v1/import/sample", headers=headers,
                           json={"profile_id": profile_id, "transactions": rows})
    assert imported.status_code == 201

    txns = client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"]
    assert sum(1 for item in txns if item["is_primary"]) == 1
    assert sum(1 for item in txns if item["counts_in_totals"]) == 1
    assert len({item["dedup_group_id"] for item in txns}) == 1

    summary = client.get("/api/v1/summary", headers=headers, params={"profile_id": profile_id, "month": "2025-01"})
    assert summary.json()["expense_paise"] == 2500
    assert summary.json()["excluded"]["duplicates"] == 1


def test_analytics_individual_analytics_routes_horizon_and_cross_profile_isolation(tmp_path):
    client, profile_id, other_profile, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    other_headers = {"Authorization": "Bearer profile-two"}

    profile_one_rows = [
        _transaction(f"p1-bill-{m}", amount=1000 if m < 4 else 1500, category="Utilities", txn_type="BILL",
                     date=f"2025-{m:02d}-10", merchant="City Power")
        for m in (1, 2, 3, 4)
    ]
    profile_two_rows = [
        _transaction(f"p2-bill-{m}", amount=2000 if m < 4 else 3200, category="Utilities", txn_type="BILL",
                     date=f"2025-{m:02d}-12", merchant="Other Utility")
        for m in (1, 2, 3, 4)
    ]
    assert client.post("/api/v1/import/sample", headers=headers,
                       json={"profile_id": profile_id, "transactions": profile_one_rows}).status_code == 201
    assert client.post("/api/v1/import/sample", headers=other_headers,
                       json={"profile_id": other_profile, "transactions": profile_two_rows}).status_code == 201

    for route in ("recurring", "anomalies", "forecast", "insights"):
        assert client.get(f"/api/v1/{route}", headers=headers, params={"profile_id": other_profile}).status_code == 404
        res = client.get(f"/api/v1/{route}", headers=headers, params={"profile_id": profile_id})
        assert res.status_code == 200
        body = res.json()
        assert body["profile_id"] == profile_id
        assert isinstance(body["items"], list) and len(body["items"]) >= 1
        assert all(item["profile_id"] == profile_id for item in body["items"])

    forecast_six = client.get("/api/v1/forecast", headers=headers, params={"profile_id": profile_id, "horizon": 6})
    assert forecast_six.status_code == 200
    assert len(forecast_six.json()["items"]) == 12
    assert {item["metric"] for item in forecast_six.json()["items"]} == {"EXPENSE", "NET"}
    assert client.get("/api/v1/forecast", headers=headers, params={"profile_id": profile_id, "horizon": 0}).status_code == 422
    assert client.get("/api/v1/forecast", headers=headers, params={"profile_id": profile_id, "horizon": 25}).status_code == 422

    p1_txn_ids = {t["id"] for t in client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"]}
    from backend.app.database import connect
    conn = connect(client.app.state.settings.database_path)
    try:
        member_txn_ids = {
            row[0]
            for row in conn.execute(
                """SELECT rm.transaction_id FROM recurring_members AS rm
                   JOIN recurring_series AS rs ON rs.id = rm.series_id
                   WHERE rs.profile_id = ?""",
                (profile_id,),
            )
        }
        assert member_txn_ids and member_txn_ids <= p1_txn_ids
        insight_evidence = json.loads(
            conn.execute("SELECT evidence_transaction_ids FROM insights WHERE profile_id=? LIMIT 1", (profile_id,)).fetchone()[0]
        )
        assert set(insight_evidence) <= p1_txn_ids
    finally:
        conn.close()


def test_analytics_correction_to_transfer_updates_counts_in_totals_and_persists_user_corrected(tmp_path):
    client, profile_id, _, _ = _client(tmp_path)
    headers = {"Authorization": "Bearer profile-one"}
    row = _transaction("xfer-1", amount=3000, category="Other", txn_type="PURCHASE", date="2025-01-10", merchant="Wallet")
    assert client.post("/api/v1/import/sample", headers=headers,
                       json={"profile_id": profile_id, "transactions": [row]}).status_code == 201

    txn = client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"][0]
    assert txn["counts_in_totals"] is True

    patched = client.patch(
        f"/api/v1/transactions/{txn['id']}",
        headers=headers,
        params={"profile_id": profile_id},
        json={"category": "Transfer", "txn_type": "SELF_TRANSFER"},
    )
    assert patched.status_code == 200
    assert patched.json()["user_corrected"] is True
    assert patched.json()["counts_in_totals"] is False

    # Subsequent analytics recompute preserves user_corrected and counts_in_totals=False
    assert client.get("/api/v1/analytics", headers=headers, params={"profile_id": profile_id}).status_code == 200
    after = client.get("/api/v1/transactions", headers=headers, params={"profile_id": profile_id}).json()["items"][0]
    assert after["category"] == "Transfer"
    assert after["txn_type"] == "SELF_TRANSFER"
    assert after["user_corrected"] is True
    assert after["counts_in_totals"] is False
    summary = client.get("/api/v1/summary", headers=headers, params={"profile_id": profile_id, "month": "2025-01"}).json()
    assert summary["expense_paise"] == 0
    assert summary["excluded"]["transfers"] == 1
