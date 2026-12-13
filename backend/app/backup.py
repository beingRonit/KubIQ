"""Consistent SQLite backup, verification, and non-destructive restore.

Design rules enforced here:

* Use SQLite's online backup API; never copy a live database file.
* Write to a temporary file, verify it, then publish atomically.
* Never overwrite the source database.
* Never overwrite an existing destination unless the operator explicitly asks;
  even then the previous file is preserved, not destroyed.
* Report failures as structured codes. Never print rows, tokens, or amounts.
"""
from __future__ import annotations

import argparse
import errno
import hashlib
import json
import os
import sqlite3
import sys
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

BACKUP_SUFFIX = ".sqlite3.bak"
SQLITE_HEADER = b"SQLite format 3\x00"
MIN_DATABASE_BYTES = 512
CORE_TABLES = ("schema_migrations", "profiles", "emails", "transactions", "ingestion_runs")
DEFAULT_BACKUP_DIRNAME = ".kubiq"


class BackupError(RuntimeError):
    """Structured failure that never carries row data."""

    def __init__(self, code: str, message: str, *, path: Path | None = None):
        super().__init__(message)
        self.code = code
        self.message = message
        self.path = str(path) if path is not None else None

    def to_dict(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": self.message, "path": self.path}}


@dataclass(frozen=True)
class DatabaseCheck:
    path: Path
    size_bytes: int
    sha256: str
    page_count: int
    tables: tuple[str, ...]
    migrations: tuple[str, ...]
    integrity: str
    foreign_key_violations: int

    def to_dict(self) -> dict:
        return {
            "ok": True,
            "path": str(self.path),
            "size_bytes": self.size_bytes,
            "sha256": self.sha256,
            "page_count": self.page_count,
            "tables": list(self.tables),
            "migrations": list(self.migrations),
            "integrity": self.integrity,
            "foreign_key_violations": self.foreign_key_violations,
        }


@dataclass(frozen=True)
class BackupResult:
    destination: Path
    check: DatabaseCheck
    created_at: str

    def to_dict(self) -> dict:
        return {
            "ok": True,
            "action": "backup",
            "destination": str(self.destination),
            "created_at": self.created_at,
            **{
                key: value
                for key, value in self.check.to_dict().items()
                if key not in {"ok", "path"}
            },
        }


@dataclass(frozen=True)
class RestoreResult:
    destination: Path
    source_backup: Path
    check: DatabaseCheck
    preserved_existing: Path | None
    restored_at: str

    def to_dict(self) -> dict:
        return {
            "ok": True,
            "action": "restore",
            "destination": str(self.destination),
            "source_backup": str(self.source_backup),
            "preserved_existing": str(self.preserved_existing) if self.preserved_existing else None,
            "restored_at": self.restored_at,
            **{
                key: value
                for key, value in self.check.to_dict().items()
                if key not in {"ok", "path"}
            },
        }


# ---------------------------------------------------------------------------
# Path and I/O helpers
# ---------------------------------------------------------------------------


def _utc_stamp(now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _same_path(left: Path, right: Path) -> bool:
    try:
        return left.resolve() == right.resolve()
    except OSError:
        return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _remove_quietly(path: Path | None) -> None:
    if path is None:
        return
    try:
        if path.exists():
            path.unlink()
    except OSError:
        pass


def _restrict_permissions(path: Path) -> None:
    """Best-effort owner-only permissions; Windows ACLs may need `icacls`."""
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _ensure_directory(path: Path) -> None:
    if path.exists() and not path.is_dir():
        raise BackupError("DESTINATION_NOT_DIRECTORY", "The destination parent path is not a directory.", path=path)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except PermissionError as exc:
        raise BackupError("PERMISSION_DENIED", "The destination directory cannot be created or written.", path=path) from exc
    except OSError as exc:
        raise _map_os_error(exc, path) from exc


def _map_os_error(exc: OSError, path: Path) -> BackupError:
    if exc.errno == errno.ENOSPC:
        return BackupError("DISK_FULL", "The destination volume has no free space.", path=path)
    if exc.errno in {errno.EACCES, errno.EPERM}:
        return BackupError("PERMISSION_DENIED", "The filesystem denied access to the requested path.", path=path)
    return BackupError("IO_ERROR", f"Filesystem operation failed (errno {exc.errno}).", path=path)


def _read_only_uri(path: Path) -> str:
    # SQLite accepts a file: URI; as_uri() percent-encodes spaces and non-ASCII.
    return Path(path).resolve().as_uri() + "?mode=ro"


def _connect_ro(path: Path) -> sqlite3.Connection:
    try:
        conn = sqlite3.connect(_read_only_uri(path), uri=True)
        conn.execute("PRAGMA foreign_keys = ON")
        return conn
    except sqlite3.Error as exc:
        raise _map_sqlite_error(exc, path) from None


def _map_sqlite_error(exc: sqlite3.Error, path: Path) -> BackupError:
    text = str(exc).lower()
    if "locked" in text or "busy" in text:
        return BackupError("SOURCE_BUSY", "The database is locked by another writer; retry later.", path=path)
    if "disk is full" in text or "disk i/o error" in text:
        return BackupError("DISK_FULL", "The destination volume ran out of space or failed an I/O operation.", path=path)
    if "not a database" in text or "malformed" in text or "encrypted" in text:
        return BackupError("INVALID_DATABASE", "The file is not a readable SQLite database.", path=path)
    if "unable to open" in text:
        return BackupError("PERMISSION_DENIED", "The database file cannot be opened.", path=path)
    return BackupError("DATABASE_ERROR", "SQLite reported an error while processing the database.", path=path)


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------


def _schema_snapshot(conn: sqlite3.Connection) -> tuple[tuple[str, ...], tuple[str, ...]]:
    tables = tuple(
        sorted(
            row[0]
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        )
    )
    migrations: tuple[str, ...] = ()
    if "schema_migrations" in tables:
        migrations = tuple(row[0] for row in conn.execute("SELECT version FROM schema_migrations ORDER BY version"))
    return tables, migrations


def verify_backup(path: Path | str) -> DatabaseCheck:
    """Validate a KubIQ database file without reading financial records."""
    path = Path(path).expanduser()
    if not path.exists():
        raise BackupError("MISSING_BACKUP", "The database file does not exist.", path=path)
    if not path.is_file():
        raise BackupError("NOT_A_FILE", "The database path is not a regular file.", path=path)
    return _verify_database(path)


def _verify_database(path: Path, *, expected_tables=None, expected_migrations=None) -> DatabaseCheck:
    try:
        size_bytes = path.stat().st_size
    except OSError as exc:
        raise _map_os_error(exc, path) from exc
    if size_bytes < MIN_DATABASE_BYTES:
        raise BackupError("EMPTY_DATABASE", "The database file is empty or truncated.", path=path)
    try:
        with open(path, "rb") as handle:
            if handle.read(len(SQLITE_HEADER)) != SQLITE_HEADER:
                raise BackupError("INVALID_DATABASE", "The file is not a SQLite database.", path=path)
    except OSError as exc:
        raise _map_os_error(exc, path) from exc

    conn = _connect_ro(path)
    try:
        try:
            integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
        except sqlite3.Error as exc:
            raise _map_sqlite_error(exc, path) from None
        integrity = integrity_rows[0][0] if integrity_rows else "unknown"
        if len(integrity_rows) != 1 or integrity != "ok":
            raise BackupError("INTEGRITY_FAILED", "SQLite integrity_check did not report a healthy database.", path=path)
        try:
            violations = len(conn.execute("PRAGMA foreign_key_check").fetchall())
            page_count = int(conn.execute("PRAGMA page_count").fetchone()[0])
            tables, migrations = _schema_snapshot(conn)
        except sqlite3.Error as exc:
            raise _map_sqlite_error(exc, path) from None
    finally:
        conn.close()

    if violations:
        raise BackupError("FOREIGN_KEY_VIOLATION", "The database contains foreign-key violations.", path=path)
    if page_count <= 0:
        raise BackupError("EMPTY_DATABASE", "The database contains no pages.", path=path)
    missing = [name for name in CORE_TABLES if name not in tables]
    if missing:
        raise BackupError("SCHEMA_MISMATCH", "Required KubIQ tables are missing.", path=path)
    if not migrations:
        raise BackupError("SCHEMA_MISMATCH", "The migration ledger is empty.", path=path)
    if expected_tables is not None and tuple(expected_tables) != tables:
        raise BackupError("SCHEMA_MISMATCH", "The database schema does not match the source.", path=path)
    if expected_migrations is not None and tuple(expected_migrations) != migrations:
        raise BackupError("SCHEMA_MISMATCH", "The migration ledger does not match the source.", path=path)

    return DatabaseCheck(
        path=path,
        size_bytes=size_bytes,
        sha256=_sha256_file(path),
        page_count=page_count,
        tables=tables,
        migrations=migrations,
        integrity=integrity,
        foreign_key_violations=violations,
    )


# ---------------------------------------------------------------------------
# Copy and publish
# ---------------------------------------------------------------------------


def _copy_database(source: Path, target: Path) -> None:
    """Copy through SQLite's backup API so the result is transactionally consistent."""
    source_conn = _connect_ro(source)
    try:
        try:
            target_conn = sqlite3.connect(target)
        except sqlite3.Error as exc:
            raise _map_sqlite_error(exc, target) from None
        try:
            source_conn.backup(target_conn)
            target_conn.commit()
        except sqlite3.Error as exc:
            raise _map_sqlite_error(exc, source) from None
        finally:
            target_conn.close()
    finally:
        source_conn.close()


def _publish(temp: Path, destination: Path, *, overwrite: bool) -> None:
    """Atomically move a verified temp file into place without silent overwrite."""
    try:
        if overwrite:
            os.replace(temp, destination)
            return
        try:
            os.link(temp, destination)
        except FileExistsError:
            raise BackupError("DESTINATION_EXISTS", "The destination already exists; choose a new path.", path=destination) from None
        except OSError:
            # Filesystems without hard links: fall back to a guarded rename.
            if destination.exists():
                raise BackupError("DESTINATION_EXISTS", "The destination already exists; choose a new path.", path=destination) from None
            os.rename(temp, destination)
        else:
            _remove_quietly(temp)
    except BackupError:
        raise
    except OSError as exc:
        raise _map_os_error(exc, destination) from exc


# ---------------------------------------------------------------------------
# Public operations
# ---------------------------------------------------------------------------


def create_backup(source: Path | str, destination: Path | str, *, now: datetime | None = None) -> BackupResult:
    source = Path(source).expanduser()
    destination = Path(destination).expanduser()
    if not source.exists():
        raise BackupError("MISSING_SOURCE", "The source database file does not exist.", path=source)
    if not source.is_file():
        raise BackupError("NOT_A_FILE", "The source database path is not a regular file.", path=source)
    if _same_path(source, destination):
        raise BackupError("SOURCE_EQUALS_DESTINATION", "The backup destination must differ from the source database.", path=destination)
    if destination.exists():
        raise BackupError("DESTINATION_EXISTS", "The destination already exists; backups are never overwritten.", path=destination)

    source_check = _verify_database(source)
    _ensure_directory(destination.parent)
    temp = destination.parent / f".{destination.name}.{uuid.uuid4().hex}.tmp"
    try:
        _copy_database(source, temp)
        _restrict_permissions(temp)
        check = _verify_database(
            temp,
            expected_tables=source_check.tables,
            expected_migrations=source_check.migrations,
        )
        _publish(temp, destination, overwrite=False)
        _restrict_permissions(destination)
    except BackupError:
        raise
    except OSError as exc:
        raise _map_os_error(exc, destination) from exc
    finally:
        _remove_quietly(temp)
    return BackupResult(destination=destination, check=check, created_at=_utc_stamp(now))


def default_active_database_paths() -> tuple[Path, ...]:
    """Paths that must not be replaced without explicit operator authorization."""
    candidates: list[Path] = []
    env_path = os.environ.get("KUBIQ_DB_PATH")
    if env_path:
        candidates.append(Path(env_path))
    try:
        from .config import load_settings

        candidates.append(load_settings().database_path)
    except Exception:  # pragma: no cover - configuration errors are reported elsewhere
        pass
    candidates.append(Path(__file__).resolve().parents[2] / "data" / "databases" / "kubiq.sqlite3")
    unique: list[Path] = []
    for candidate in candidates:
        if not any(_same_path(candidate, existing) for existing in unique):
            unique.append(candidate)
    return tuple(unique)


def restore_backup(
    backup: Path | str,
    destination: Path | str,
    *,
    overwrite: bool = False,
    allow_active_database: bool = False,
    active_database_paths: tuple[Path, ...] | None = None,
    now: datetime | None = None,
) -> RestoreResult:
    backup = Path(backup).expanduser()
    destination = Path(destination).expanduser()
    if not backup.exists():
        raise BackupError("MISSING_BACKUP", "The backup file does not exist.", path=backup)
    if not backup.is_file():
        raise BackupError("NOT_A_FILE", "The backup path is not a regular file.", path=backup)
    if _same_path(backup, destination):
        raise BackupError("SOURCE_EQUALS_DESTINATION", "The restore destination must differ from the backup.", path=destination)

    backup_check = _verify_database(backup)

    active = active_database_paths if active_database_paths is not None else default_active_database_paths()
    if not allow_active_database and any(_same_path(destination, path) for path in active):
        raise BackupError(
            "ACTIVE_DATABASE_PROTECTED",
            "Refusing to replace an active KubIQ database; restore elsewhere and promote manually.",
            path=destination,
        )
    if destination.exists() and not overwrite:
        raise BackupError("DESTINATION_EXISTS", "The restore destination already exists; choose a new path.", path=destination)

    _ensure_directory(destination.parent)
    temp = destination.parent / f".{destination.name}.{uuid.uuid4().hex}.tmp"
    preserved: Path | None = None
    try:
        _copy_database(backup, temp)
        _restrict_permissions(temp)
        check = _verify_database(
            temp,
            expected_tables=backup_check.tables,
            expected_migrations=backup_check.migrations,
        )
        if destination.exists():
            preserved = destination.with_name(f"{destination.name}.pre-restore-{_utc_stamp(now)}")
            if preserved.exists():
                raise BackupError("DESTINATION_EXISTS", "The preservation path already exists; retry later.", path=preserved)
            try:
                os.replace(destination, preserved)
            except OSError as exc:
                raise _map_os_error(exc, destination) from exc
        try:
            _publish(temp, destination, overwrite=False)
        except BaseException:
            if preserved is not None and not destination.exists():
                try:
                    os.replace(preserved, destination)
                except OSError:
                    pass
            raise
        _restrict_permissions(destination)
    except BackupError:
        raise
    except OSError as exc:
        raise _map_os_error(exc, destination) from exc
    finally:
        _remove_quietly(temp)
    return RestoreResult(
        destination=destination,
        source_backup=backup,
        check=check,
        preserved_existing=preserved,
        restored_at=_utc_stamp(now),
    )


# ---------------------------------------------------------------------------
# Operator CLI
# ---------------------------------------------------------------------------


def _default_backup_dir() -> Path:
    configured = os.environ.get("KUBIQ_BACKUP_DIR")
    if configured:
        return Path(configured)
    return Path.home() / DEFAULT_BACKUP_DIRNAME / "backups"


def _default_source() -> Path:
    env_path = os.environ.get("KUBIQ_DB_PATH")
    if env_path:
        return Path(env_path)
    from .config import load_settings

    return load_settings().database_path


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m backend.app.backup",
        description="Create, verify, or restore a KubIQ SQLite database backup.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="Write a verified, consistent backup copy.")
    create.add_argument("--source", help="Source database (default: configured KubIQ database).")
    create.add_argument("--destination", help="Exact backup file path.")
    create.add_argument("--backup-dir", help="Directory for an auto-named backup file.")

    verify = sub.add_parser("verify", help="Validate an existing backup without printing records.")
    verify.add_argument("--backup", required=True)

    restore = sub.add_parser("restore", help="Restore a verified backup into a separate destination.")
    restore.add_argument("--backup", required=True)
    restore.add_argument("--destination", required=True)
    restore.add_argument("--overwrite", action="store_true", help="Preserve the existing destination and replace it.")
    restore.add_argument(
        "--allow-active-database",
        action="store_true",
        help="Explicitly authorize restoring onto the configured active database path.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        if args.command == "create":
            source = Path(args.source) if args.source else _default_source()
            if args.destination:
                destination = Path(args.destination)
            else:
                backup_dir = Path(args.backup_dir) if args.backup_dir else _default_backup_dir()
                destination = backup_dir / f"kubiq-{_utc_stamp()}{BACKUP_SUFFIX}"
            result = create_backup(source, destination).to_dict()
            print(json.dumps(result, indent=2))
            return 0
        if args.command == "verify":
            check = verify_backup(Path(args.backup))
            print(json.dumps({"ok": True, "action": "verify", **check.to_dict()}, indent=2))
            return 0
        if args.command == "restore":
            result = restore_backup(
                Path(args.backup),
                Path(args.destination),
                overwrite=args.overwrite,
                allow_active_database=args.allow_active_database,
            ).to_dict()
            print(json.dumps(result, indent=2))
            return 0
    except BackupError as exc:
        print(json.dumps(exc.to_dict(), indent=2), file=sys.stderr)
        return 1
    return 2


if __name__ == "__main__":  # pragma: no cover - exercised through main()
    raise SystemExit(main())
