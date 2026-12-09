"""Database commands. Run from the repository root:

python -m citeflow.db migrate      apply pending migrations
python -m citeflow.db load-demo    migrate, then load the synthetic demo set
python -m citeflow.db add-user NAME [--role admin|reviewer]
                                   migrate, then add a login (asks for the password)
"""

import argparse
import getpass
import sys
from collections.abc import Sequence

from citeflow.api.auth import hash_password
from citeflow.config import Settings
from citeflow.db import connect, migrate
from citeflow.db.demo import load_demo
from citeflow.db.repository import create_user
from citeflow.models import UserRole

MIN_PASSWORD = 12


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m citeflow.db")
    parser.add_argument("command", choices=["migrate", "load-demo", "add-user"])
    parser.add_argument("username", nargs="?")
    parser.add_argument("--role", choices=[r.value for r in UserRole], default="reviewer")
    args = parser.parse_args(argv)
    if (args.command == "add-user") != (args.username is not None):
        parser.error("add-user needs a username; the other commands take none")
    if args.command == "add-user":
        password = getpass.getpass("Password: ")
        if len(password) < MIN_PASSWORD:
            raise SystemExit(f"The password needs at least {MIN_PASSWORD} characters.")
        if getpass.getpass("Password again: ") != password:
            raise SystemExit("The passwords are not the same.")

    path = Settings().db_path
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


if __name__ == "__main__":
    sys.exit(main())
