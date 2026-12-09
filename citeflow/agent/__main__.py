"""Run the agent from the command line, with the provider CITEFLOW_PROVIDER names. Run from the
repository root:

python -m citeflow.agent run --task N              start a run on a new or failed task
python -m citeflow.agent run --scenario ID         load a golden dev scenario, then run it
python -m citeflow.agent decide --approval N approve|reject [--reason TEXT]
                                                   decide an approval, then resume its run

Output is ids, statuses and tool names only (SYNTHETIC TEST DATA).
"""

import argparse
import sqlite3
import sys
from collections.abc import Sequence
from pathlib import Path

import anyio

from citeflow.agent.loop import drive, start
from citeflow.config import Settings
from citeflow.db import connect, migrate
from citeflow.db.demo import load_base, load_scenario
from citeflow.db.repository import decide_approval, get_approval, get_run, get_task
from citeflow.models import ApprovalStatus
from citeflow.providers import make_provider
from universe.build import load_facts
from universe.schema import load_golden

DEV_FILE = Path(__file__).resolve().parents[2] / "eval" / "golden" / "dev.json"


def _load_dev_scenario(conn: sqlite3.Connection, scenario_id: str) -> int:
    golden = load_golden(DEV_FILE)  # dev split only: the held-out file is never loaded here
    scenario = next((s for s in golden.scenarios if s.id == scenario_id), None)
    if scenario is None:
        raise SystemExit(f"No dev scenario {scenario_id}.")
    load_base(conn, golden.base)
    task_id = load_scenario(conn, scenario, load_facts()["business"]["name"])
    if task_id is None:
        row = conn.execute("SELECT id FROM tasks WHERE email_id = ?", (scenario.email.id,))
        task_id = int(row.fetchone()["id"])
    return task_id


def _report(conn: sqlite3.Connection, run_id: int) -> None:
    run = get_run(conn, run_id)
    task = get_task(conn, run["task_id"])
    print(f"Run {run_id} on task {task['id']}: task is {task['status']}")
    if task["stop_reason"]:
        print(f"  stop_reason: {task['stop_reason']}")
    if run["fail_reason"]:
        print(f"  fail_reason: {run['fail_reason']}")
    for s in conn.execute("SELECT * FROM steps WHERE run_id = ? ORDER BY seq", (run_id,)):
        what = s["tool_name"] or s["kind"]
        flag = "  (error)" if s["error"] else ""
        print(f"  {s['seq']:>3} {what:<24} {s['duration_ms']:>7} ms{flag}")
    pending = conn.execute(
        "SELECT id, kind FROM approvals WHERE run_id = ? AND status = 'pending'", (run_id,)
    ).fetchone()
    if pending:
        print(f"  waiting for approval {pending['id']} ({pending['kind']})")
    print(
        f"  tokens: {run['input_tokens']} in, {run['output_tokens']} out,"
        f" {run['cached_tokens']} cached; cost {run['cost_microusd'] / 1_000_000:.4f} USD"
    )


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m citeflow.agent")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run")
    which = run.add_mutually_exclusive_group(required=True)
    which.add_argument("--task", type=int)
    which.add_argument("--scenario")
    decide = sub.add_parser("decide")
    decide.add_argument("--approval", type=int, required=True)
    decide.add_argument("decision", choices=["approve", "reject"])
    decide.add_argument("--reason")
    args = parser.parse_args(argv)

    settings = Settings()
    provider = make_provider(settings)
    settings.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(settings.db_path)
    try:
        migrate(conn)
        if args.command == "run":
            task_id = args.task or _load_dev_scenario(conn, args.scenario)
            run_id = anyio.run(start, conn, task_id, provider, settings)
        else:
            decision = (
                ApprovalStatus.APPROVED if args.decision == "approve" else ApprovalStatus.REJECTED
            )
            decide_approval(conn, args.approval, decision, reason=args.reason)
            run_id = get_approval(conn, args.approval)["run_id"]
            anyio.run(drive, conn, run_id, provider, settings)
        _report(conn, run_id)
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
