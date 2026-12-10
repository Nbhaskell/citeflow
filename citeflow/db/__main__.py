"""Database commands. Run from the repository root:

python -m citeflow.db migrate      apply pending migrations
python -m citeflow.db load-demo    migrate, then load the synthetic demo set
python -m citeflow.db add-user NAME [--role admin|reviewer]
                                   migrate, then add a login (asks for the password)
python -m citeflow.db backup FILE  copy the database to FILE while the API runs
"""

import argparse
import getpass
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

from citeflow.api.auth import hash_password
from citeflow.config import Settings
from citeflow.db import connect, migrate
from citeflow.db.demo import load_demo
from citeflow.db.repository import create_user
from citeflow.models import UserRole

MIN_PASSWORD = 12


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m citeflow.db")
    parser.add_argument("command", choices=["migrate", "load-demo", "add-user", "backup"])
    parser.add_argument("username", nargs="?", help="add-user: the login; backup: the file")
    parser.add_argument("--role", choices=[r.value for r in UserRole], default="reviewer")
    args = parser.parse_args(argv)
    if (args.command in ("add-user", "backup")) != (args.username is not None):
        parser.error("add-user needs a username and backup a file; the other commands take none")
    if args.command == "add-user":
        password = getpass.getpass("Password: ")
        if len(password) < MIN_PASSWORD:
            raise SystemExit(f"The password needs at least {MIN_PASSWORD} characters.")
        if getpass.getpass("Password again: ") != password:
            raise SystemExit("The passwords are not the same.")

    path = Settings().db_path
    if args.command == "backup":
        return backup(path, args.username)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(path)
    try:
        applied = migrate(conn)
        total = conn.execute("SELECT COUNT(*) FROM schema_migrations").fetchone()[0]
        for version in applied:
            print(f"Applied migration {version}")
        if not applied:
            print(f"Database is up to date ({total} migrations)")
        if args.command == "load-demo":
            print(f"Added {load_demo(conn)} demo tasks (synthetic data)")
        if args.command == "add-user":
            user_id = create_user(conn, args.username, hash_password(password), UserRole(args.role))
            print(f"Added user {user_id} ({args.role})")
    finally:
        conn.close()
    return 0


def backup(source: Path, dest: str) -> int:
    """SQLite's online backup: a consistent copy even while the API writes."""
    # mode=rw: a missing database is an error, not a new empty file backed up as if it were real.
    src = sqlite3.connect(f"{source.resolve().as_uri()}?mode=rw", uri=True)
    out = sqlite3.connect(dest)
    try:
        src.backup(out)
    finally:
        out.close()
        src.close()
    print(f"Backed up the database to {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
