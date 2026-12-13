import sqlite3

import pytest

from backend.app.database import connect, migrate


def test_migration_is_repeatable_and_schema_is_complete(tmp_path):
    db = tmp_path / "kubiq.sqlite3"
    migrate(db)
    migrate(db)

    conn = connect(db)
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        assert {
            "schema_migrations", "profiles", "consents", "ingestion_runs", "emails", "dedup_groups",
            "transactions", "recurring_series", "recurring_members", "anomalies", "forecasts", "insights",
            "gmail_connections", "gmail_oauth_states", "auth_sessions",
        } <= tables
        assert [tuple(row) for row in conn.execute("SELECT version FROM schema_migrations")] == [("0001",), ("0002",), ("0003",), ("0004",), ("0005",)]
        assert {row[1] for row in conn.execute("PRAGMA index_list('transactions')")} >= {"idx_txn_profile_date", "idx_txn_merchant"}
        run_columns = {row[1] for row in conn.execute("PRAGMA table_info('ingestion_runs')")}
        assert "emails_rejected" in run_columns
        gmail_columns = {row[1] for row in conn.execute("PRAGMA table_info('gmail_connections')")}
        assert {"encrypted_refresh_token", "encrypted_access_token", "history_id", "status"} <= gmail_columns
        assert "body_text" not in gmail_columns
        session_columns = {row[1] for row in conn.execute("PRAGMA table_info('auth_sessions')")}
        assert {"token_hash", "profile_id", "is_admin", "created_at", "expires_at", "revoked_at"} <= session_columns
        assert "token" not in session_columns
    finally:
        conn.close()


def test_foreign_keys_taxonomy_amount_and_date_constraints(tmp_path):
    db = tmp_path / "kubiq.sqlite3"
    migrate(db)
    conn = connect(db)
    try:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at) VALUES (99,'x','h','x.test','2025-01-01')")
        profile_id = conn.execute("INSERT INTO profiles(name,source_type) VALUES ('Synthetic','sample')").lastrowid
        email_id = conn.execute("INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at) VALUES (?, 'm1','h','sample.test','2025-01-01')", (profile_id,)).lastrowid
        base = (profile_id, email_id, "DEBIT", 100, "INR", "2025-01-03", "Shop", "SHOP", "Food", "PURCHASE")
        conn.execute("INSERT INTO transactions(profile_id,email_id,direction,amount_paise,currency,txn_date,merchant_raw,merchant_norm,category,txn_type) VALUES (?,?,?,?,?,?,?,?,?,?)", base)
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO transactions(profile_id,email_id,direction,amount_paise,currency,txn_date,category,txn_type) VALUES (?,?,?, ?,?,?,?,?)", (profile_id, email_id, "DEBIT", -1, "INR", "2025-01-03", "Food", "PURCHASE"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO transactions(profile_id,email_id,direction,amount_paise,currency,txn_date,category,txn_type) VALUES (?,?,?, ?,?,?,?,?)", (profile_id, email_id, "DEBIT", 1, "INR", "03/01/2025", "Food", "PURCHASE"))
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO transactions(profile_id,email_id,direction,amount_paise,currency,txn_date,category,txn_type) VALUES (?,?,?, ?,?,?,?,?)", (profile_id, email_id, "DEBIT", 1, "INR", "2025-01-03", "Invalid", "PURCHASE"))
    finally:
        conn.close()


def test_profile_delete_cascades_related_rows(tmp_path):
    db = tmp_path / "kubiq.sqlite3"
    migrate(db)
    conn = connect(db)
    try:
        profile_id = conn.execute("INSERT INTO profiles(name,source_type) VALUES ('Synthetic','sample')").lastrowid
        conn.execute("INSERT INTO consents(profile_id,scope,granted_at) VALUES (?, 'synthetic-test', '2025-01-01')", (profile_id,))
        conn.execute("INSERT INTO ingestion_runs(profile_id,source_type) VALUES (?, 'sample')", (profile_id,))
        conn.execute("INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at) VALUES (?, 'm1','h','sample.test','2025-01-01')", (profile_id,))
        conn.execute("DELETE FROM profiles WHERE id=?", (profile_id,))
        for table in ("consents", "ingestion_runs", "emails"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE profile_id=?", (profile_id,)).fetchone()[0] == 0
    finally:
        conn.close()


def test_failed_migration_rolls_back_partial_schema(tmp_path):
    db = tmp_path / "failed.sqlite3"
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "0001_broken.sql").write_text(
        "CREATE TABLE should_rollback (id INTEGER PRIMARY KEY);\n"
        "INSERT INTO missing_table VALUES (1);\n",
        encoding="utf-8",
    )
    with pytest.raises(sqlite3.OperationalError):
        migrate(db, migrations)
    conn = connect(db)
    try:
        assert conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='should_rollback'").fetchone() is None
        assert conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0] == 0
    finally:
        conn.close()
