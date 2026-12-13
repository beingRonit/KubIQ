"""SQLite connection, versioned migration runner, and transaction helpers."""
from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator


MIGRATIONS = Path(__file__).resolve().parents[1] / "migrations"


def connect(path: Path | str) -> sqlite3.Connection:
    db_path = Path(path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=10, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    return conn


def migrate(path: Path | str, migration_dir: Path = MIGRATIONS) -> None:
    conn = connect(path)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
        for migration in sorted(migration_dir.glob("[0-9]*_*.sql")):
            version = migration.name.split("_", 1)[0]
            conn.execute("BEGIN IMMEDIATE")
            try:
                # Recheck after acquiring the write lock so concurrent startup is safe.
                if conn.execute("SELECT 1 FROM schema_migrations WHERE version=?", (version,)).fetchone():
                    conn.commit()
                    continue
                script = migration.read_text(encoding="utf-8")
                pending = ""
                for line in script.splitlines(keepends=True):
                    pending += line
                    if sqlite3.complete_statement(pending):
                        statement = pending.strip()
                        pending = ""
                        if statement and not statement.upper().startswith("PRAGMA "):
                            conn.execute(statement)
                if pending.strip():
                    raise ValueError(f"Incomplete SQL statement in migration {migration.name}")
                conn.execute("INSERT INTO schema_migrations(version) VALUES (?)", (version,))
                conn.commit()
            except Exception:
                conn.rollback()
                raise
    finally:
        conn.close()


@contextmanager
def transaction(path: Path | str) -> Iterator[sqlite3.Connection]:
    conn = connect(path)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
