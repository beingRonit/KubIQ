from datetime import timedelta

from backend.app.config import Settings
from backend.app.database import connect
from backend.app.email_processing_adapter import EmailProcessingResult
from backend.app.main import create_app
from backend.app.sync_service import MAX_ATTEMPTS, iso_utc, recover_stale_claims, utc_now
from backend.tests.test_api import ASGIClient
import backend.app.main as api_module


def _email(message_id, body="INR 150.00 debited at Sample Cafe on 2025-03-10 Ref: DUR001"):
    return {
        "message_id": message_id,
        "sender_domain": "alerts.synthetic.test",
        "received_at": "2025-03-10T09:30:00+05:30",
        "subject": "Payment alert",
        "body_text": body,
    }


def _setup(tmp_path):
    settings = Settings(tmp_path / "db.sqlite3", tmp_path / "metrics.json", "admin-secret", {})
    client = ASGIClient(create_app(settings))
    admin = {"Authorization": "Bearer admin-secret"}
    p1 = client.post("/api/v1/profiles", headers=admin, json={"name": "P1", "source_type": "sample"}).json()["id"]
    p2 = client.post("/api/v1/profiles", headers=admin, json={"name": "P2", "source_type": "sample"}).json()["id"]
    settings.profile_tokens.update({"tok-1": p1, "tok-2": p2})
    return client, p1, p2, {"Authorization": "Bearer tok-1"}, {"Authorization": "Bearer tok-2"}


def test_durable_run_and_message_state_and_retry_via_source_replay(tmp_path, monkeypatch):
    client, p1, _, h1, _ = _setup(tmp_path)
    msg = _email("dur-1")
    monkeypatch.setattr(
        api_module,
        "process_raw_email",
        lambda e: EmailProcessingResult("FAILED", "FAILED", None, None, error_code="CLASSIFIER_FAILURE"),
    )
    first = client.post("/api/v1/import/sample", headers=h1, json={"profile_id": p1, "emails": [msg]})
    assert first.status_code == 201
    body = first.json()
    run_id = body["run_id"]
    assert body["retryable"] == 1
    assert body["needs_source_replay"] == 1

    # Retry WITHOUT source replay leaves needs_source_replay=True and does not fake recovery
    no_replay = client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={"profile_id": p1, "emails": [], "force": True})
    assert no_replay.status_code == 200
    assert no_replay.json()["emails_needs_replay"] == 1
    assert no_replay.json()["emails"][0]["needs_source_replay"] is True
    assert no_replay.json()["emails"][0]["processing_status"] == "FAILED"

    # Retry WITH mismatched content hash returns 409 IDEMPOTENCY_CONFLICT
    bad_replay = client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={
        "profile_id": p1,
        "emails": [_email("dur-1", body="TAMPERED CONTENT")],
        "force": True,
    })
    assert bad_replay.status_code == 409
    assert bad_replay.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    # Retry WITH matching source replay succeeds and clears retryable/needs_source_replay
    monkeypatch.undo()
    ok_replay = client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={
        "profile_id": p1,
        "emails": [msg],
        "force": True,
    })
    assert ok_replay.status_code == 200
    assert ok_replay.json()["status"] == "COMPLETED"
    assert ok_replay.json()["transactions_created"] == 1
    assert ok_replay.json()["emails_retryable"] == 0
    assert ok_replay.json()["emails_needs_replay"] == 0
    assert ok_replay.json()["analytics_status"] == "COMPLETED"

    # Repeated retry is idempotent (no duplicate transactions)
    again = client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={"profile_id": p1, "emails": [msg], "force": True})
    assert again.status_code == 200
    assert again.json()["transactions_created"] == 1
    assert client.get("/api/v1/transactions", headers=h1, params={"profile_id": p1}).json()["count"] == 1


def test_retry_exhaustion_and_non_retryable_validation_failure(tmp_path, monkeypatch):
    client, p1, _, h1, _ = _setup(tmp_path)
    msg = _email("exhaust-1")
    monkeypatch.setattr(
        api_module,
        "process_raw_email",
        lambda e: EmailProcessingResult("FAILED", "FAILED", None, None, error_code="CLASSIFIER_FAILURE"),
    )
    res = client.post("/api/v1/import/sample", headers=h1, json={"profile_id": p1, "emails": [msg]})
    run_id = res.json()["run_id"]
    for _ in range(MAX_ATTEMPTS - 1):
        res = client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={"profile_id": p1, "emails": [msg], "force": True})
        assert res.status_code == 200
    assert res.json()["emails_retryable"] == 0
    assert res.json()["emails"][0]["attempt_count"] == MAX_ATTEMPTS
    assert res.json()["emails"][0]["retryable"] is False

    # Non-retryable validation failure (INVALID_CLASSIFIER_OUTPUT) is immediately non-retryable
    perm_msg = _email("perm-1")
    monkeypatch.setattr(
        api_module,
        "process_raw_email",
        lambda e: EmailProcessingResult("FAILED", "FAILED", None, None, error_code="INVALID_CLASSIFIER_OUTPUT"),
    )
    perm_res = client.post("/api/v1/import/sample", headers=h1, json={"profile_id": p1, "emails": [perm_msg]})
    assert perm_res.status_code == 201
    assert perm_res.json()["retryable"] == 0
    assert perm_res.json()["failed"] == 1


def test_stale_claim_recovery_and_concurrent_claim_prevention(tmp_path, monkeypatch):
    client, p1, _, h1, _ = _setup(tmp_path)
    now = utc_now()
    conn = connect(client.app.state.settings.database_path)
    try:
        run_id = conn.execute(
            "INSERT INTO ingestion_runs(profile_id,source_type,status,analytics_status) VALUES (?,'sample','RUNNING','PENDING')",
            (p1,),
        ).lastrowid
        # Stale expired PROCESSING claim (crashed worker)
        conn.execute(
            """INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at,
               processing_status,attempt_count,claim_expires_at,claimed_by,run_id)
               VALUES (?,'stale-1','hash-s','alerts.synthetic.test','2025-03-10','PROCESSING',1,?,'worker-dead',?)""",
            (p1, iso_utc(now - timedelta(minutes=10)), run_id),
        )
        # Active unexpired PROCESSING claim (concurrent worker)
        conn.execute(
            """INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at,
               processing_status,attempt_count,claim_expires_at,claimed_by,run_id)
               VALUES (?,'active-1','hash-a','alerts.synthetic.test','2025-03-10','PROCESSING',1,?,'worker-live',?)""",
            (p1, iso_utc(now + timedelta(minutes=10)), run_id),
        )
        recovered = recover_stale_claims(conn, p1, now=now)
        assert recovered == 1
        stale_row = conn.execute("SELECT processing_status,retryable,needs_source_replay,last_error_code,claimed_by FROM emails WHERE source_message_id='stale-1'").fetchone()
        assert tuple(stale_row) == ("FAILED", 1, 1, "STALE_CLAIM_EXPIRED", None)
        active_row = conn.execute("SELECT processing_status,claimed_by FROM emails WHERE source_message_id='active-1'").fetchone()
        assert tuple(active_row) == ("PROCESSING", "worker-live")
    finally:
        conn.close()


def test_analytics_analytics_failure_is_recoverable_without_duplicate_rows(tmp_path, monkeypatch):
    client, p1, _, h1, _ = _setup(tmp_path)
    msg = _email("m2-fail-1")

    import backend.app.sync_service as sync_mod
    monkeypatch.setattr(sync_mod, "recompute_profile_analytics", lambda *a, **kw: (_ for _ in ()).throw(RuntimeError("transient analytics failure")))
    res = client.post("/api/v1/import/sample", headers=h1, json={"profile_id": p1, "emails": [msg]})
    assert res.status_code == 201
    body = res.json()
    run_id = body["run_id"]
    assert body["transactions_created"] == 1
    assert body["analytics_status"] == "FAILED"
    assert body["status"] == "PARTIAL"

    # Recover analytics via retry endpoint without re-creating duplicate transactions or analytics rows
    monkeypatch.undo()
    recovered = client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={"profile_id": p1})
    assert recovered.status_code == 200
    assert recovered.json()["analytics_status"] == "COMPLETED"
    assert recovered.json()["status"] == "COMPLETED"
    assert client.get("/api/v1/transactions", headers=h1, params={"profile_id": p1}).json()["count"] == 1

    # Repeated recovery does not duplicate analytics rows
    client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h1, json={"profile_id": p1})
    conn = connect(client.app.state.settings.database_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM dedup_groups WHERE profile_id=?", (p1,)).fetchone()[0] == 1
        assert conn.execute("SELECT COUNT(*) FROM forecasts WHERE profile_id=?", (p1,)).fetchone()[0] == 6
    finally:
        conn.close()


def test_ingestion_runs_auth_isolation_privacy_and_gmail_disabled(tmp_path):
    client, p1, p2, h1, h2 = _setup(tmp_path)
    secret_body = "INR 150.00 debited at Secret Cafe on 2025-03-10 Ref: PRIV999"
    res = client.post("/api/v1/import/sample", headers=h1, json={"profile_id": p1, "emails": [_email("priv-1", body=secret_body)]})
    run_id = res.json()["run_id"]

    # Auth required & cross-profile blocked
    assert client.get("/api/v1/ingestion-runs", params={"profile_id": p1}).status_code == 401
    assert client.get("/api/v1/ingestion-runs", headers=h2, params={"profile_id": p1}).status_code == 404
    assert client.get(f"/api/v1/ingestion-runs/{run_id}", headers=h2, params={"profile_id": p1}).status_code == 404
    assert client.post(f"/api/v1/ingestion-runs/{run_id}/retry", headers=h2, json={"profile_id": p1}).status_code == 404

    # Run detail never exposes raw body_text
    detail = client.get(f"/api/v1/ingestion-runs/{run_id}", headers=h1, params={"profile_id": p1})
    assert detail.status_code == 200
    assert secret_body not in detail.text
    assert "body_text" not in detail.json()["emails"][0]

    # Gmail/mbox still 501 DISABLED
    assert client.post("/api/v1/import/gmail", headers=h1, json={"profile_id": p1}).status_code == 501
    assert client.post("/api/v1/import/mbox", headers=h1).status_code == 501
