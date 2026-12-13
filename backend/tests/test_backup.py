"""Phase 10.2 backup/restore and recovery tests on isolated temporary databases."""
import errno
import hashlib
import json
import sqlite3

import pytest

from backend.app import backup
from backend.app.backup import BackupError, create_backup, default_active_database_paths, restore_backup, verify_backup
from backend.app.database import connect, migrate

SENSITIVE_MERCHANT = "SENSITIVE-MERCHANT-NAME"
TOKEN_HASH = "a" * 64


def _seed(path):
    migrate(path)
    conn = connect(path)
    try:
        profile_id = conn.execute(
            "INSERT INTO profiles(name,source_type) VALUES ('Synthetic','sample')"
        ).lastrowid
        email_id = conn.execute(
            """INSERT INTO emails(profile_id,source_message_id,content_hash,sender_domain,received_at,
                                  is_transaction,processing_status,processed_at)
               VALUES (?, 'mail-1', 'hash-1', 'sample.test', '2025-01-01', 1, 'COMPLETED', '2025-01-01')""",
            (profile_id,),
        ).lastrowid
        conn.execute(
            """INSERT INTO transactions(profile_id,email_id,direction,amount_paise,currency,txn_date,
                                        merchant_raw,merchant_norm,reference_id,category,txn_type)
               VALUES (?,?,'DEBIT',129900,'INR','2025-01-15',?,?,'ref-1','Food','PURCHASE')""",
            (profile_id, email_id, SENSITIVE_MERCHANT, SENSITIVE_MERCHANT),
        )
        conn.execute(
            """INSERT INTO ingestion_runs(profile_id,source_type,status) VALUES (?, 'sample', 'COMPLETED')""",
            (profile_id,),
        )
        conn.execute(
            """INSERT INTO auth_sessions(token_hash,profile_id,is_admin,created_at,expires_at)
               VALUES (?,?,0,'2026-01-01T00:00:00Z','2026-01-01T12:00:00Z')""",
            (TOKEN_HASH, profile_id),
        )
    finally:
        conn.close()
    return profile_id


def _counts(path):
    conn = sqlite3.connect(path)
    try:
        return {
            table: conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("profiles", "emails", "transactions", "ingestion_runs", "auth_sessions", "schema_migrations")
        }
    finally:
        conn.close()


def _sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _leftovers(directory):
    return [item.name for item in directory.iterdir() if item.name.endswith(".tmp")]


def test_backup_is_verified_and_matches_source(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    destination = tmp_path / "backups" / "kubiq-20261203T000000Z.sqlite3.bak"

    result = create_backup(source, destination)

    assert result.destination == destination and destination.is_file()
    assert result.check.integrity == "ok" and result.check.foreign_key_violations == 0
    assert result.check.page_count > 0 and result.check.size_bytes == destination.stat().st_size
    assert "0004" in result.check.migrations
    assert result.check.sha256 == _sha256(destination)
    assert _counts(destination) == _counts(source)
    assert _leftovers(destination.parent) == []


def test_backup_uses_committed_state_while_a_writer_transaction_is_open(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    before = _counts(source)
    writer = connect(source)
    try:
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("INSERT INTO profiles(name,source_type) VALUES ('Uncommitted','sample')")
        result = create_backup(source, tmp_path / "open-writer.bak")
        assert _counts(result.destination) == before
        writer.rollback()
    finally:
        writer.close()


def test_backup_never_overwrites_an_existing_backup(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    destination = tmp_path / "one.bak"
    create_backup(source, destination)
    original_hash = _sha256(destination)
    with pytest.raises(BackupError) as raised:
        create_backup(source, destination)
    assert raised.value.code == "DESTINATION_EXISTS"
    assert _sha256(destination) == original_hash
    assert sorted(item.name for item in tmp_path.iterdir() if item.name.endswith(".bak")) == ["one.bak"]


def test_backup_refuses_to_overwrite_the_source(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    with pytest.raises(BackupError) as raised:
        create_backup(source, source)
    assert raised.value.code == "SOURCE_EQUALS_DESTINATION"


def test_backup_reports_missing_source(tmp_path):
    with pytest.raises(BackupError) as raised:
        create_backup(tmp_path / "absent.sqlite3", tmp_path / "out.bak")
    assert raised.value.code == "MISSING_SOURCE"
    assert not (tmp_path / "out.bak").exists()


def test_backup_rejects_a_file_that_is_not_a_database(tmp_path):
    source = tmp_path / "garbage.sqlite3"
    source.write_bytes(b"this is not a sqlite database" * 40)
    with pytest.raises(BackupError) as raised:
        create_backup(source, tmp_path / "out.bak")
    assert raised.value.code == "INVALID_DATABASE"
    assert not (tmp_path / "out.bak").exists()


def test_backup_verification_failure_does_not_publish_a_partial_file(tmp_path, monkeypatch):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    real_verify = backup._verify_database
    calls = {"count": 0}

    def failing_verify(path, **kwargs):
        calls["count"] += 1
        if calls["count"] >= 2:
            raise BackupError("INTEGRITY_FAILED", "simulated verification failure", path=path)
        return real_verify(path, **kwargs)

    monkeypatch.setattr(backup, "_verify_database", failing_verify)
    with pytest.raises(BackupError) as raised:
        create_backup(source, tmp_path / "failed.bak")
    assert raised.value.code == "INTEGRITY_FAILED"
    assert not (tmp_path / "failed.bak").exists()
    assert _leftovers(tmp_path) == []


def test_backup_maps_disk_full_and_permission_errors(tmp_path, monkeypatch):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)

    def disk_full(temp, destination, *, overwrite):
        raise OSError(errno.ENOSPC, "no space")

    monkeypatch.setattr(backup, "_publish", disk_full)
    with pytest.raises(BackupError) as raised:
        create_backup(source, tmp_path / "full.bak")
    assert raised.value.code == "DISK_FULL"
    assert not (tmp_path / "full.bak").exists()
    assert _leftovers(tmp_path) == []

    def denied(temp, destination, *, overwrite):
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(backup, "_publish", denied)
    with pytest.raises(BackupError) as raised:
        create_backup(source, tmp_path / "denied.bak")
    assert raised.value.code == "PERMISSION_DENIED"
    assert not (tmp_path / "denied.bak").exists()


def test_interrupted_backup_leaves_nothing_behind(tmp_path, monkeypatch):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)

    def interrupted(source_path, temp_path):
        temp_path.write_bytes(b"partial bytes")
        raise KeyboardInterrupt()

    monkeypatch.setattr(backup, "_copy_database", interrupted)
    with pytest.raises(KeyboardInterrupt):
        create_backup(source, tmp_path / "interrupted.bak")
    assert not (tmp_path / "interrupted.bak").exists()
    assert _leftovers(tmp_path) == []


def test_verify_rejects_corrupt_truncated_and_empty_files(tmp_path):
    empty = tmp_path / "empty.sqlite3"
    empty.write_bytes(b"")
    with pytest.raises(BackupError) as raised:
        verify_backup(empty)
    assert raised.value.code == "EMPTY_DATABASE"

    garbage = tmp_path / "garbage.sqlite3"
    garbage.write_bytes(b"x" * 4096)
    with pytest.raises(BackupError) as raised:
        verify_backup(garbage)
    assert raised.value.code == "INVALID_DATABASE"

    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    good = tmp_path / "good.bak"
    create_backup(source, good)
    truncated = tmp_path / "truncated.bak"
    payload = good.read_bytes()
    truncated.write_bytes(payload[: len(payload) // 2])
    with pytest.raises(BackupError) as raised:
        verify_backup(truncated)
    assert raised.value.code in {"INTEGRITY_FAILED", "INVALID_DATABASE", "DATABASE_ERROR"}

    with pytest.raises(BackupError) as raised:
        verify_backup(tmp_path)
    assert raised.value.code == "NOT_A_FILE"


def test_restore_to_separate_path_matches_backup(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "snapshot.bak"
    create_backup(source, backup_path)
    restored = tmp_path / "restored" / "kubiq.sqlite3"

    result = restore_backup(backup_path, restored, active_database_paths=())

    assert result.destination == restored and restored.is_file()
    assert result.preserved_existing is None
    assert result.check.migrations == verify_backup(backup_path).migrations
    assert _counts(restored) == _counts(backup_path)
    assert verify_backup(restored).integrity == "ok"
    assert restored.resolve() != backup_path.resolve()
    assert _leftovers(restored.parent) == []


def test_restore_refuses_existing_destination_without_overwrite(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "snapshot.bak"
    create_backup(source, backup_path)
    destination = tmp_path / "existing.sqlite3"
    destination.write_bytes(b"do-not-touch")

    with pytest.raises(BackupError) as raised:
        restore_backup(backup_path, destination, active_database_paths=())
    assert raised.value.code == "DESTINATION_EXISTS"
    assert destination.read_bytes() == b"do-not-touch"


def test_restore_with_overwrite_preserves_the_previous_file(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "snapshot.bak"
    create_backup(source, backup_path)
    destination = tmp_path / "existing.sqlite3"
    destination.write_bytes(b"previous contents")

    result = restore_backup(backup_path, destination, overwrite=True, active_database_paths=())

    assert result.preserved_existing is not None
    assert result.preserved_existing.read_bytes() == b"previous contents"
    assert verify_backup(result.destination).integrity == "ok"
    assert _counts(result.destination) == _counts(source)


def test_failed_restore_does_not_touch_the_existing_destination(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "snapshot.bak"
    create_backup(source, backup_path)
    corrupted = tmp_path / "corrupted.bak"
    corrupted.write_bytes(b"broken" * 200)
    destination = tmp_path / "existing.sqlite3"
    destination.write_bytes(b"keep-me")
    before = _sha256(destination)

    with pytest.raises(BackupError):
        restore_backup(corrupted, destination, overwrite=True, active_database_paths=())
    assert _sha256(destination) == before
    assert [item.name for item in tmp_path.iterdir() if "pre-restore" in item.name] == []


def test_restore_protects_the_active_database_path(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "snapshot.bak"
    create_backup(source, backup_path)
    active = tmp_path / "live.sqlite3"

    with pytest.raises(BackupError) as raised:
        restore_backup(backup_path, active, active_database_paths=(active,))
    assert raised.value.code == "ACTIVE_DATABASE_PROTECTED"
    assert not active.exists()

    result = restore_backup(
        backup_path,
        active,
        allow_active_database=True,
        active_database_paths=(active,),
    )
    assert result.destination == active and active.is_file()


def test_default_active_paths_include_the_configured_database_location():
    paths = [str(path).replace("\\", "/").lower() for path in default_active_database_paths()]
    assert any(item.endswith("data/databases/kubiq.sqlite3") for item in paths)


def test_backup_survives_source_deletion_and_restores(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    expected = _counts(source)
    backup_path = tmp_path / "snapshot.bak"
    create_backup(source, backup_path)
    source.unlink()

    assert verify_backup(backup_path).integrity == "ok"
    restored = tmp_path / "recovered.sqlite3"
    restore_backup(backup_path, restored, active_database_paths=())
    assert _counts(restored) == expected


def test_backup_refuses_foreign_key_violations(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    raw = sqlite3.connect(source)
    try:
        raw.execute("PRAGMA foreign_keys = OFF")
        raw.execute(
            """INSERT INTO auth_sessions(token_hash,profile_id,is_admin,created_at,expires_at)
               VALUES ('orphan', 999, 0, '2026-01-01T00:00:00Z', '2026-01-01T12:00:00Z')"""
        )
        raw.commit()
    finally:
        raw.close()

    with pytest.raises(BackupError) as raised:
        create_backup(source, tmp_path / "orphaned.bak")
    assert raised.value.code == "FOREIGN_KEY_VIOLATION"
    assert not (tmp_path / "orphaned.bak").exists()


def test_cli_output_contains_no_financial_or_token_data(tmp_path, capsys):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "cli.bak"
    restored = tmp_path / "cli-restored.sqlite3"

    assert backup.main(["create", "--source", str(source), "--destination", str(backup_path)]) == 0
    created = capsys.readouterr().out
    assert json.loads(created)["ok"] is True

    assert backup.main(["verify", "--backup", str(backup_path)]) == 0
    verified = capsys.readouterr().out
    assert json.loads(verified)["integrity"] == "ok"

    assert backup.main(["restore", "--backup", str(backup_path), "--destination", str(restored)]) == 0
    restored_out = capsys.readouterr().out
    assert json.loads(restored_out)["ok"] is True

    combined = created + verified + restored_out
    assert SENSITIVE_MERCHANT not in combined
    assert TOKEN_HASH not in combined

    assert backup.main(["verify", "--backup", str(tmp_path / "absent.bak")]) == 1
    error = capsys.readouterr().err
    assert json.loads(error)["error"]["code"] == "MISSING_BACKUP"


def test_backup_and_restore_do_not_log_sensitive_values(tmp_path, caplog):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    backup_path = tmp_path / "quiet.bak"
    with caplog.at_level("DEBUG"):
        create_backup(source, backup_path)
        restore_backup(backup_path, tmp_path / "quiet-restored.sqlite3", active_database_paths=())
    assert SENSITIVE_MERCHANT not in caplog.text
    assert TOKEN_HASH not in caplog.text


def test_destination_parent_is_created_and_validated(tmp_path):
    source = tmp_path / "kubiq.sqlite3"
    _seed(source)
    nested = tmp_path / "a" / "b" / "c" / "nested.bak"
    result = create_backup(source, nested)
    assert result.destination.is_file()

    blocked = tmp_path / "blocked-parent"
    blocked.write_text("not a directory", encoding="utf-8")
    with pytest.raises(BackupError) as raised:
        create_backup(source, blocked / "backup.bak")
    assert raised.value.code == "DESTINATION_NOT_DIRECTORY"
