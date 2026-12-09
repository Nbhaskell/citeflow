"""Serve the tools of one run over stdio, for any MCP client. Run from the repository root:

python -m citeflow.tools --run-id 1
"""

import argparse
import sys
from collections.abc import Sequence

from citeflow.config import Settings
from citeflow.db import connect
from citeflow.tools.server import create_server


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m citeflow.tools")
    parser.add_argument("--run-id", type=int, required=True)
    args = parser.parse_args(argv)
    path = Settings().db_path
    if not path.exists():
        parser.error("no database; run `python -m citeflow.db load-demo` first")
    conn = connect(path)
    try:
        create_server(conn, args.run_id).run()  # stdio
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
