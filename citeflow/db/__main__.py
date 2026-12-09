"""Database commands. Run from the repository root:

python -m citeflow.db migrate      apply pending migrations
python -m citeflow.db load-demo    migrate, then load the synthetic demo set
"""

import argparse
import sys
from collections.abc import Sequence

from citeflow.config import Settings
from citeflow.db import connect, migrate
from citeflow.db.demo import load_demo


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m citeflow.db")
    parser.add_argument("command", choices=["migrate", "load-demo"])
    args = parser.parse_args(argv)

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
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
