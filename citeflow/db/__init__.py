"""SQLite connection and numbered SQL migrations. See docs/BACKEND_SCHEMA.md section 6.

Connections run in autocommit mode with foreign keys on and WAL for file databases. Code that
needs several writes to succeed or fail together uses `transaction(conn)`.
"""

import re
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_MIGRATION_NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")


class MigrationError(Exception):
    """A migration file is malformed, missing, or failed to apply."""


_last_tick = datetime.min.replace(tzinfo=UTC)


def now() -> str:
    """The current time as an ISO 8601 UTC string, to the millisecond.

    Strictly increasing within a process, so rows written one after the other sort in order.
    """
    global _last_tick
    tick = datetime.now(UTC)
    tick = tick.replace(microsecond=tick.microsecond // 1000 * 1000)
    if tick <= _last_tick:
        tick = _last_tick + timedelta(milliseconds=1)
    _last_tick = tick
    return tick.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def connect(path: str | Path, *, any_thread: bool = False) -> sqlite3.Connection:
    """Open the database. `any_thread` lets one connection be used from several threads, one at
    a time (a web request may start on one worker thread and finish on another)."""
    connection = sqlite3.connect(str(path), isolation_level=None, check_same_thread=not any_thread)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    if str(path) != ":memory:":
        connection.execute("PRAGMA journal_mode = WAL")
    return connection


@contextmanager
def transaction(connection: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """All the writes inside succeed together or none of them do."""
    nested = connection.in_transaction
    savepoint = "citeflow_nested"
    connection.execute(f"SAVEPOINT {savepoint}" if nested else "BEGIN IMMEDIATE")
    try:
        yield connection
    except BaseException:
        connection.execute(f"ROLLBACK TO {savepoint}" if nested else "ROLLBACK")
        if nested:
            connection.execute(f"RELEASE {savepoint}")
        raise
    connection.execute(f"RELEASE {savepoint}" if nested else "COMMIT")


def _is_code(statement: str) -> bool:
    return any(not line.strip().startswith("--") for line in statement.splitlines() if line.strip())


def _statements(sql: str) -> Iterator[str]:
    """Split a script into complete statements, ignoring chunks that are only comments."""
    buffer = ""
    for line in sql.splitlines(keepends=True):
        buffer += line
        if sqlite3.complete_statement(buffer):
            if _is_code(buffer):
                yield buffer.strip()
            buffer = ""
    if buffer.strip() and _is_code(buffer):
        yield buffer.strip()


def _discover(folder: Path) -> dict[int, tuple[str, Path]]:
    found: dict[int, tuple[str, Path]] = {}
    for path in sorted(folder.glob("*.sql")):
        match = _MIGRATION_NAME.match(path.name)
        if match is None:
            raise MigrationError(f"Migration file name must look like 0001_name.sql: {path.name}")
        version = int(match.group(1))
        if version in found:
            raise MigrationError(f"Two migration files share version {version} (duplicate).")
        found[version] = (match.group(2), path)
    for expected, actual in enumerate(sorted(found), start=1):
        if actual != expected:
            raise MigrationError(f"Migration numbers have a gap: version {expected} is missing.")
    return found


def _applied(connection: sqlite3.Connection) -> set[int]:
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'schema_migrations'"
    ).fetchone()
    if exists is None:
        return set()
    return {row["version"] for row in connection.execute("SELECT version FROM schema_migrations")}


def migrate(connection: sqlite3.Connection, folder: Path = MIGRATIONS_DIR) -> list[int]:
    """Apply pending migrations in order, each in its own transaction. Returns the versions."""
    available = _discover(folder)
    applied = _applied(connection)
    missing = applied - set(available)
    if missing:
        raise MigrationError(f"Applied migration(s) {sorted(missing)} are missing from {folder}.")
    done: list[int] = []
    for version in sorted(set(available) - applied):
        name, path = available[version]
        try:
            with transaction(connection):
                for statement in _statements(path.read_text(encoding="utf-8")):
                    connection.execute(statement)
                connection.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, now()),
                )
        except sqlite3.Error as error:
            raise MigrationError(f"Migration {version:04d}_{name} failed: {error}") from error
        done.append(version)
    return done
