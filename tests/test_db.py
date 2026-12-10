"""Migrations: apply to an empty database, are idempotent, and fail loudly when malformed."""

import sqlite3
from pathlib import Path

import pytest

from citeflow.db import MIGRATIONS_DIR, MigrationError, connect, migrate, now
from citeflow.db.__main__ import main

TABLES = {
    "schema_migrations",
    "users",
    "vendors",
    "purchase_orders",
    "po_lines",
    "past_invoices",
    "emails",
    "attachments",
    "tasks",
    "task_events",
    "runs",
    "steps",
    "approvals",
    "reply_drafts",
    "exports",
    "payment_entries",
    "spend_archive",
}


def tables(c: sqlite3.Connection) -> set[str]:
    rows = c.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    return {r["name"] for r in rows}


def snapshot(c: sqlite3.Connection) -> list[tuple[str, str]]:
    return [tuple(r) for r in c.execute("SELECT name, sql FROM sqlite_master ORDER BY name")]


def test_migrating_an_empty_database_creates_every_documented_table(
    conn: sqlite3.Connection,
) -> None:
    assert tables(conn) == TABLES
    doc = (Path(__file__).parents[1] / "docs" / "BACKEND_SCHEMA.md").read_text(encoding="utf-8")
    for table in TABLES:
        assert f"**`{table}`**" in doc, table


def test_migrating_again_applies_nothing_and_changes_nothing(conn: sqlite3.Connection) -> None:
    before = snapshot(conn)
    assert migrate(conn) == []
    assert snapshot(conn) == before
    rows = conn.execute("SELECT version, name FROM schema_migrations").fetchall()
    assert [tuple(r) for r in rows] == [
        (1, "init"),
        (2, "reject_reason"),
        (3, "spend_archive"),
    ]


def test_foreign_keys_are_enforced(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO purchase_orders (number, vendor_id, po_date, status, created_at)"
            " VALUES ('PO-1', 'NOPE', '2026-01-01', 'open', 'x')"
        )


def test_tables_are_strict(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO exports (entry_count, total_cents, content, sha256, created_at)"
            " VALUES (1, 12.5, 'csv', ?, 'x')",
            ("a" * 64,),
        )


def test_file_databases_use_write_ahead_logging(tmp_path: Path) -> None:
    c = connect(tmp_path / "x.db")
    assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    c.close()


def write(folder: Path, files: dict[str, str]) -> Path:
    folder.mkdir()
    for name, sql in files.items():
        (folder / name).write_text(sql, encoding="utf-8")
    return folder


BOOK = "CREATE TABLE schema_migrations (version INTEGER PRIMARY KEY, name TEXT, applied_at TEXT);"


def test_a_failing_migration_rolls_back_completely(tmp_path: Path) -> None:
    folder = write(
        tmp_path / "m",
        {"0001_a.sql": BOOK, "0002_b.sql": "CREATE TABLE t (x INTEGER);\nNOT SQL;"},
    )
    c = connect(":memory:")
    with pytest.raises(MigrationError, match="0002_b"):
        migrate(c, folder)
    assert "t" not in tables(c)
    assert [r[0] for r in c.execute("SELECT version FROM schema_migrations")] == [1]


@pytest.mark.parametrize(
    ("files", "message"),
    [
        ({"0001_a.sql": BOOK, "0003_c.sql": "SELECT 1;"}, "gap"),
        ({"0001_a.sql": BOOK, "0001_b.sql": "SELECT 1;"}, "duplicate"),
        ({"1_a.sql": BOOK}, "0001_name.sql"),
    ],
)
def test_migration_files_must_be_numbered_without_gaps_or_duplicates(
    tmp_path: Path, files: dict[str, str], message: str
) -> None:
    with pytest.raises(MigrationError, match=message):
        migrate(connect(":memory:"), write(tmp_path / "m", files))


def test_an_applied_migration_that_disappears_is_an_error(tmp_path: Path) -> None:
    c = connect(":memory:")
    migrate(c, write(tmp_path / "m", {"0001_a.sql": BOOK, "0002_b.sql": "SELECT 1;"}))
    with pytest.raises(MigrationError, match="missing"):
        migrate(c, write(tmp_path / "n", {"0001_a.sql": BOOK}))


def test_the_shipped_migrations_are_numbered_from_one() -> None:
    assert sorted(p.name for p in MIGRATIONS_DIR.glob("*.sql"))[0] == "0001_init.sql"


def test_cli_migrates_then_loads_the_demo_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "sub" / "citeflow.db"
    monkeypatch.chdir(tmp_path)  # no local .env file is read
    for name in ("CITEFLOW_PROVIDER", "CITEFLOW_ALLOW_HOSTED", "CITEFLOW_ANTHROPIC_MODEL"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CITEFLOW_DB_PATH", str(db))
    assert main(["migrate"]) == 0
    assert main(["load-demo"]) == 0
    assert main(["load-demo"]) == 0
    out = capsys.readouterr().out
    assert "Applied migration 1" in out
    assert "Added 6 demo tasks" in out and "Added 0 demo tasks" in out
    c = connect(db)
    assert c.execute("SELECT COUNT(*) FROM tasks WHERE status = 'new'").fetchone()[0] == 6
    c.close()


def test_timestamps_are_iso_utc_and_strictly_increasing() -> None:
    stamps = [now() for _ in range(50)]
    assert stamps == sorted(set(stamps))
    assert all(s.endswith("Z") and len(s) == 24 for s in stamps)


def test_cli_adds_a_user_with_an_argon2_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "citeflow.db"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CITEFLOW_DB_PATH", str(db))
    monkeypatch.setattr("getpass.getpass", lambda prompt: "a-long-test-password")
    assert main(["add-user", "rev1", "--role", "admin"]) == 0
    assert "Added user 1 (admin)" in capsys.readouterr().out
    c = connect(db)
    row = c.execute("SELECT * FROM users").fetchone()
    c.close()
    assert row["username"] == "rev1" and row["role"] == "admin"
    assert row["password_hash"].startswith("$argon2id$")
    with pytest.raises(SystemExit):
        main(["add-user"])
    monkeypatch.setattr("getpass.getpass", lambda prompt: "short")
    with pytest.raises(SystemExit):
        main(["add-user", "rev2"])


def test_cli_backup_copies_the_database_while_it_is_open(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db, copy = tmp_path / "citeflow.db", tmp_path / "backup.db"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("CITEFLOW_DB_PATH", str(db))
    assert main(["load-demo"]) == 0
    live = connect(db)  # an open connection, as the API has
    assert main(["backup", str(copy)]) == 0
    live.close()
    c = connect(copy)
    assert c.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] == 6
    c.close()
    with pytest.raises(SystemExit):
        main(["backup"])
    monkeypatch.setenv("CITEFLOW_DB_PATH", str(tmp_path / "missing.db"))
    with pytest.raises(sqlite3.OperationalError):
        main(["backup", str(tmp_path / "empty.db")])
    assert not (tmp_path / "missing.db").exists()
