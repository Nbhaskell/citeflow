"""Run the agent on golden scenarios and save one JSON line per scenario run. Run from the
repository root:

python -m evaluation.run --split dev --repeats 3          every dev scenario, three passes
python -m evaluation.run --split dev --scenario ID        one dev scenario
python -m evaluation.run --resume eval/runs/FILE.jsonl    finish an interrupted run
python -m evaluation.run --split heldout --once           the held-out run, once per model

The provider and model come from the settings (CITEFLOW_PROVIDER and the model variables). Each
scenario runs in its own temporary database, so no run sees another's payment entries. The
simulated reviewer approves every proposal, so the run goes on to its end; the scorer judges the
proposal itself. Records hold tool names, structured arguments, check codes and counts, never
email, invoice or model text (SYNTHETIC TEST DATA).
"""

import argparse
import hashlib
import json
import sqlite3
import subprocess
import sys
import tempfile
import time
from collections.abc import Iterator, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import anyio

from citeflow.agent.loop import drive, start
from citeflow.agent.prompts import PROMPT_VERSION
from citeflow.config import Settings
from citeflow.db import connect, migrate
from citeflow.db.demo import load_base, load_scenario
from citeflow.db.repository import decide_approval, get_run, get_task
from citeflow.models import ApprovalStatus, Provider, TaskStatus
from citeflow.providers import make_provider
from citeflow.providers.base import ModelProvider
from universe.build import load_facts
from universe.schema import GoldenFile, Scenario, load_golden

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = ROOT / "eval" / "golden"
RUNS = ROOT / "eval" / "runs"
# Free text the model writes (reply body, notes, summaries) is left out of the records.
FREE_TEXT = {"subject", "body", "note", "summary"}
MAX_DECISIONS = 5  # write tools are called at most once each; more means a loop


def git_state() -> dict[str, Any]:
    def git(*args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=ROOT, capture_output=True, text=True, check=True
        ).stdout.strip()

    return {
        "commit": git("rev-parse", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--", ".", ":!eval/runs")),
    }


def header(
    split: str, golden_path: Path, provider: ModelProvider, settings: Settings
) -> dict[str, Any]:
    golden = load_golden(golden_path)
    return {
        "kind": "header",
        "synthetic": True,
        "split": split,
        "golden": {
            "name": golden.name,
            "version": golden.version,
            "sha256": hashlib.sha256(golden_path.read_bytes()).hexdigest(),
        },
        "provider": provider.name,
        "model": provider.model,
        "prompt_version": PROMPT_VERSION,
        "settings": {
            "max_steps": settings.max_steps,
            "max_tokens": settings.max_tokens,
            "max_seconds": settings.max_seconds,
        },
        "started_at": datetime.now(UTC).isoformat(timespec="seconds"),
        **git_state(),
    }


def read_records(path: Path) -> Iterator[dict[str, Any]]:
    with path.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                yield json.loads(line)


def results(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The scenario records of a run file, without its header and resume lines."""
    return [r for r in rows if r.get("kind") == "result"]


def _drop_torn_line(path: Path) -> None:
    """Remove a last line that a crash cut off in the middle, so the file can be resumed."""
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    try:
        json.loads(lines[-1])
    except json.JSONDecodeError:
        path.write_text("".join(lines[:-1]), encoding="utf-8")


def _codes(value: Any) -> Iterator[str]:
    """Every `code` value in a tool result: the check codes computed in code."""
    if isinstance(value, dict):
        for k, v in value.items():
            if k == "code" and isinstance(v, str):
                yield v
            else:
                yield from _codes(v)
    elif isinstance(value, list):
        for v in value:
            yield from _codes(v)


def record(
    conn: sqlite3.Connection, run_id: int, scenario: Scenario, repeat: int
) -> dict[str, Any]:
    run = get_run(conn, run_id)
    task = get_task(conn, run["task_id"])
    steps = conn.execute("SELECT * FROM steps WHERE run_id = ? ORDER BY seq", (run_id,)).fetchall()
    tools = []
    codes: set[str] = set()
    for s in steps:
        if s["kind"] != "tool_call":
            continue
        args = json.loads(s["arguments_json"] or "null")
        if isinstance(args, dict):
            args = {k: v for k, v in args.items() if k not in FREE_TEXT}
        tools.append({"tool": s["tool_name"], "arguments": args, "error": s["error"] is not None})
        if s["result_json"] and s["tool_name"] in ("compare_invoice_to_po", "check_invoice"):
            codes.update(_codes(json.loads(s["result_json"])))
    proposals = [
        {
            "kind": a["kind"],
            "proposed": {
                k: v for k, v in json.loads(a["proposed_json"]).items() if k not in FREE_TEXT
            },
        }
        for a in conn.execute("SELECT * FROM approvals WHERE run_id = ? ORDER BY id", (run_id,))
    ]
    model_steps = [s for s in steps if s["kind"] == "model_call"]
    return {
        "kind": "result",
        "scenario": scenario.id,
        "family": scenario.family,
        "repeat": repeat,
        "task_status": task["status"],
        "stop_reason": task["stop_reason"],
        "outcome": run["outcome"],
        "fail_reason": run["fail_reason"],
        "tools": tools,
        "codes": sorted(codes),
        "proposals": proposals,
        "model_calls": len(model_steps),
        "input_tokens": run["input_tokens"],
        "output_tokens": run["output_tokens"],
        "cached_tokens": run["cached_tokens"],
        "cost_microusd": run["cost_microusd"],
        "active_ms": sum(s["duration_ms"] for s in steps),
    }


def _spend_by_day(runs_dir: Path, app_db: Path) -> dict[str, int]:
    """Hosted spend so far, by UTC day: earlier evaluation records plus the app database."""
    days: dict[str, int] = {}
    for path in runs_dir.glob("*.jsonl"):
        rows = list(read_records(path))
        if not rows or rows[0].get("provider") != Provider.ANTHROPIC:
            continue
        for r in results(rows):
            day = r.get("started_at", rows[0]["started_at"])[:10]
            days[day] = days.get(day, 0) + r.get("cost_microusd", 0)
    if app_db.exists():
        app = sqlite3.connect(f"file:{app_db.as_posix()}?mode=ro", uri=True)
        try:
            for day, cost in app.execute(
                "SELECT substr(s.started_at, 1, 10), SUM(s.cost_microusd) FROM steps s"
                " JOIN runs r ON r.id = s.run_id WHERE r.provider = ? GROUP BY 1"
                " UNION ALL SELECT day, cost_microusd FROM spend_archive",
                (Provider.ANTHROPIC,),
            ):
                days[day] = days.get(day, 0) + cost
        except sqlite3.OperationalError:
            pass  # an app database from before the spend tables: nothing to add
        finally:
            app.close()
    return days


async def run_one(
    golden: GoldenFile,
    scenario: Scenario,
    repeat: int,
    provider: ModelProvider,
    settings: Settings,
    spend: dict[str, int],
) -> dict[str, Any]:
    """One scenario in a fresh database. The spend of earlier runs is copied into the database's
    spend archive, so the loop's spending limits count it."""
    started = datetime.now(UTC).isoformat(timespec="seconds")
    wall = time.monotonic()
    with tempfile.TemporaryDirectory() as tmp:
        conn = connect(Path(tmp) / "eval.db")
        try:
            migrate(conn)
            conn.executemany(
                "INSERT INTO spend_archive (day, cost_microusd) VALUES (?, ?)",
                sorted(spend.items()),
            )
            conn.commit()
            load_base(conn, golden.base)
            task_id = load_scenario(conn, scenario, load_facts()["business"]["name"])
            assert task_id is not None
            error = None
            run_id = None
            try:
                run_id = await start(conn, task_id, provider, settings)
                for _ in range(MAX_DECISIONS):
                    if get_task(conn, task_id)["status"] != TaskStatus.AWAITING_APPROVAL:
                        break
                    pending = conn.execute(
                        "SELECT id FROM approvals WHERE run_id = ? AND status = 'pending'",
                        (run_id,),
                    ).fetchone()
                    decide_approval(conn, pending["id"], ApprovalStatus.APPROVED)
                    await drive(conn, run_id, provider, settings)
            except Exception as exc:  # the record says what broke; the next scenario goes on
                error = type(exc).__name__
            if run_id is None:
                run_id = conn.execute("SELECT max(id) FROM runs").fetchone()[0]
            if run_id is None:
                rec: dict[str, Any] = {
                    "kind": "result",
                    "scenario": scenario.id,
                    "family": scenario.family,
                    "repeat": repeat,
                }
            else:
                rec = record(conn, run_id, scenario, repeat)
            rec["error"] = error
        finally:
            conn.close()
    rec["started_at"] = started
    rec["wall_ms"] = int((time.monotonic() - wall) * 1000)
    return rec


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m evaluation.run")
    parser.add_argument("--split", choices=["dev", "heldout"], default="dev")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--scenario", action="append", help="only this scenario id (repeatable)")
    parser.add_argument("--resume", type=Path, help="a partial run file to finish")
    parser.add_argument("--once", action="store_true", help="required for the held-out split")
    parser.add_argument("--label", default="", help="added to the run file name")
    args = parser.parse_args(argv)

    settings = Settings()
    provider = make_provider(settings)
    RUNS.mkdir(parents=True, exist_ok=True)

    if args.resume:
        out = args.resume.resolve()
        _drop_torn_line(out)
        head = next(read_records(out))
        if (head["provider"], head["model"]) != (provider.name, provider.model):
            raise SystemExit("The resumed file was made with another provider or model.")
        split, repeats, only = head["split"], head["repeats"], head.get("only")
        done = {(r["scenario"], r["repeat"]) for r in results(list(read_records(out)))}
        resumed = {"kind": "resume", "at": datetime.now(UTC).isoformat(timespec="seconds")}
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(resumed | git_state()) + "\n")
    else:
        split, repeats, only = args.split, args.repeats, args.scenario
        if split == "heldout":
            if not args.once:
                raise SystemExit("The held-out split runs once per model: add --once.")
            for path in RUNS.glob("heldout-*.jsonl"):
                head = next(read_records(path))
                if (head["provider"], head["model"]) == (provider.name, provider.model):
                    raise SystemExit(f"{path.name} is already a held-out run of this model.")
        model = (provider.model or "none").replace(":", "-").replace("/", "-")
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        label = f"-{args.label}" if args.label else ""
        out = RUNS / f"{split}-{provider.name}-{model}{label}-{stamp}.jsonl"
        head = header(split, GOLDEN / f"{split}.json", provider, settings)
        head.update(repeats=repeats, only=only)
        out.write_text(json.dumps(head) + "\n", encoding="utf-8")
        done = set()

    golden_path = GOLDEN / f"{split}.json"
    if hashlib.sha256(golden_path.read_bytes()).hexdigest() != head["golden"]["sha256"]:
        raise SystemExit("The golden file changed since this run started.")
    golden = load_golden(golden_path)
    scenarios = [s for s in golden.scenarios if not only or s.id in only]
    if only and len(scenarios) != len(only):
        raise SystemExit("Unknown scenario id.")

    print(f"Writing {out.relative_to(ROOT)}")
    for repeat in range(repeats):  # pass by pass, so an early stop still has whole passes
        for scenario in scenarios:
            if (scenario.id, repeat) in done:
                continue
            spend = _spend_by_day(RUNS, settings.db_path)
            rec = anyio.run(run_one, golden, scenario, repeat, provider, settings, spend)
            with out.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec) + "\n")
            print(
                f"  pass {repeat} {scenario.id:<32} {rec.get('task_status')}"
                f" {rec.get('stop_reason') or ''} {rec.get('fail_reason') or ''}"
                f" {rec['wall_ms'] / 1000:.0f} s",
                flush=True,
            )
            if rec.get("fail_reason") == "spend_limit":
                print("Spending limit reached; stopped. Resume later with --resume.")
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
