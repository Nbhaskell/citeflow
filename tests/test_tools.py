"""The MCP tool server, through the SDK's in-memory client.

SYNTHETIC TEST DATA (universe/demo.json).

Acceptance (Phase 4): a client lists and calls every tool, and no write tool changes data
without an approval.
"""

import hashlib
import json
import logging
import os
import sqlite3
import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp_types import CallToolResult

from citeflow.db import connect, migrate
from citeflow.db.demo import load_demo
from citeflow.db.repository import create_task, decide_approval, end_run, get_task, start_run
from citeflow.models import (
    ApprovalStatus,
    FailReason,
    Provider,
    RunOutcome,
    TaskStatus,
    ToolName,
)
from citeflow.tools.server import create_server

# Tables a tool call may change: the trace and the approval queue. Everything else is data.
TRACE = {"runs", "steps", "approvals", "tasks", "task_events", "schema_migrations"}


@pytest.fixture
def db(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    load_demo(conn)
    yield conn


def task_of(conn: sqlite3.Connection, email_id: str) -> int:
    row = conn.execute("SELECT id FROM tasks WHERE email_id = ?", (email_id,)).fetchone()
    return int(row["id"]) if row else create_task(conn, email_id)


def run_on(conn: sqlite3.Connection, email_id: str) -> int:
    return start_run(conn, task_of(conn, email_id), Provider.FAKE, None, "test")


def call(
    conn: sqlite3.Connection, run_id: int, *calls: tuple[str, dict[str, Any]]
) -> list[CallToolResult]:
    async def go() -> list[CallToolResult]:
        async with Client(create_server(conn, run_id)) as client:
            return [await client.call_tool(name, args) for name, args in calls]

    return anyio.run(go)


def ok(result: CallToolResult) -> dict[str, Any]:
    assert not result.is_error, result.content
    content: dict[str, Any] | None = result.structured_content
    assert content is not None
    return content


def error(result: CallToolResult) -> str:
    assert result.is_error
    text = result.content[0].text  # type: ignore[union-attr]
    assert isinstance(text, str)
    return text


def data_snapshot(conn: sqlite3.Connection) -> dict[str, str]:
    tables = [
        r[0]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        if r[0] not in TRACE and not r[0].startswith("sqlite_")
    ]
    snap = {}
    for t in tables:
        rows = conn.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall()
        snap[t] = hashlib.sha256(repr([tuple(r) for r in rows]).encode()).hexdigest()
    return snap


CLEAN = "msg-0001"  # demo-clean_match: Ledgerwell, PO-3117


def clean_ids(conn: sqlite3.Connection) -> tuple[str, str]:
    attachment = conn.execute("SELECT id FROM attachments WHERE email_id = ?", (CLEAN,)).fetchone()
    vendor = conn.execute(
        "SELECT id FROM vendors WHERE email = 'hello@ledgerwell.example.com'"
    ).fetchone()
    return attachment["id"], vendor["id"]


# Listing


def test_the_server_lists_every_tool_with_an_argument_schema(db: sqlite3.Connection) -> None:
    async def go() -> list[Any]:
        async with Client(create_server(db, run_on(db, CLEAN))) as client:
            return (await client.list_tools()).tools

    tools = anyio.run(go)
    assert {t.name for t in tools} == {t.value for t in ToolName}
    for t in tools:
        assert t.input_schema["type"] == "object"
        assert t.description


def test_money_arguments_are_strict_integers(db: sqlite3.Connection) -> None:
    async def go() -> dict[str, Any]:
        async with Client(create_server(db, run_on(db, CLEAN))) as client:
            tools = (await client.list_tools()).tools
            return next(t for t in tools if t.name == "propose_payment_entry").input_schema

    schema = anyio.run(go)
    assert schema["properties"]["amount_cents"]["type"] == "integer"
    assert set(schema["required"]) == {"vendor_id", "invoice_number", "amount_cents", "due_date"}


# Every tool, on the clean demo scenario


def test_a_client_calls_every_read_and_check_tool(db: sqlite3.Connection) -> None:
    run_id = run_on(db, CLEAN)
    attachment, vendor = clean_ids(db)
    results = call(
        db,
        run_id,
        ("list_new_emails", {}),
        ("read_email", {"email_id": CLEAN}),
        ("read_invoice", {"attachment_id": attachment}),
        ("find_vendor", {"email_domain": "LEDGERWELL.example.com"}),
        ("find_purchase_order", {"po_number": "PO-3117"}),
        ("find_purchase_order", {"vendor_id": vendor}),
        ("list_vendor_invoices", {"vendor_id": vendor}),
        ("compare_invoice_to_po", {"attachment_id": attachment, "po_number": "PO-3117"}),
        ("check_invoice", {"attachment_id": attachment, "vendor_id": vendor}),
    )
    new, email, invoice, vendors, po, open_pos, history, compare, check = map(ok, results)
    # The running task's email is no longer new; the other five demo emails are.
    assert CLEAN not in {e["email_id"] for e in new["emails"]}
    assert len(new["emails"]) == 5
    assert email["attachment_ids"] == [attachment]
    assert invoice["fields"]["po_number"] == "PO-3117"
    assert isinstance(invoice["fields"]["total_cents"], int)
    assert "SYNTHETIC TEST DATA" in invoice["text"]
    assert [v["vendor_id"] for v in vendors["vendors"]] == [vendor]
    assert vendors["vendors"][0]["bank_on_file"]["routing"].startswith("SYN-")
    assert po["purchase_orders"][0]["lines"]
    assert "PO-3117" in {p["po_number"] for p in open_pos["purchase_orders"]}
    assert set(history) == {"past_invoices", "payment_entries"}
    assert compare == {"findings": []}
    assert check == {"findings": []}
    steps = db.execute(
        "SELECT seq, kind, tool_name, arguments_json, error FROM steps WHERE run_id = ?"
        " ORDER BY seq",
        (run_id,),
    ).fetchall()
    assert [s["tool_name"] for s in steps] == [
        "list_new_emails",
        "read_email",
        "read_invoice",
        "find_vendor",
        "find_purchase_order",
        "find_purchase_order",
        "list_vendor_invoices",
        "compare_invoice_to_po",
        "check_invoice",
    ]
    assert all(s["kind"] == "tool_call" and s["error"] is None for s in steps)
    assert json.loads(steps[1]["arguments_json"]) == {"email_id": CLEAN}


def test_find_vendor_matches_an_alias_with_case_and_spaces_ignored(db: sqlite3.Connection) -> None:
    (found,) = call(db, run_on(db, CLEAN), ("find_vendor", {"name": "  millrace plumbing supply "}))
    assert [v["vendor_id"] for v in ok(found)["vendors"]] == ["V01"]


@pytest.mark.parametrize(
    "args",
    [{}, {"name": "A", "email_domain": "b.example.com"}],
    ids=["neither", "both"],
)
def test_find_vendor_needs_exactly_one_key(db: sqlite3.Connection, args: dict[str, str]) -> None:
    (result,) = call(db, run_on(db, CLEAN), ("find_vendor", args))
    assert "exactly one" in error(result)


def test_an_unknown_id_is_an_error_result_recorded_on_the_step(db: sqlite3.Connection) -> None:
    run_id = run_on(db, CLEAN)
    (result,) = call(db, run_id, ("read_email", {"email_id": "msg-9999"}))
    assert "No email with that id" in error(result)
    step = db.execute("SELECT error FROM steps WHERE run_id = ?", (run_id,)).fetchone()
    assert step["error"] == "No email with that id."


def test_the_checks_find_what_the_demo_plants(db: sqlite3.Connection) -> None:
    fernbank = db.execute(
        "SELECT id FROM vendors WHERE email = 'billing@fernbanksafety.example.com'"
    ).fetchone()["id"]

    def check_codes(email_id: str) -> list[str]:
        attachment = db.execute(
            "SELECT id FROM attachments WHERE email_id = ?", (email_id,)
        ).fetchone()["id"]
        (check,) = call(
            db,
            run_on(db, email_id),
            ("check_invoice", {"attachment_id": attachment, "vendor_id": fernbank}),
        )
        return [f["code"] for f in ok(check)["findings"]]

    assert "DUPLICATE_SUSPECT" in check_codes("msg-0003")  # demo-duplicate_invoice
    assert check_codes("msg-0004") == ["BANK_DETAILS_CHANGED"]  # demo-bank_details_changed


def test_an_unreadable_invoice_is_an_error_result(db: sqlite3.Connection) -> None:
    db.execute("UPDATE attachments SET content = X'255044462D' WHERE email_id = ?", (CLEAN,))
    attachment, _ = clean_ids(db)
    (result,) = call(db, run_on(db, CLEAN), ("read_invoice", {"attachment_id": attachment}))
    assert "not a readable PDF" in error(result)


# Write tools: approvals only


def test_no_write_tool_changes_data_without_an_approval(db: sqlite3.Connection) -> None:
    """TRD section 10: every write tool creates a pending approval and pauses the run; no draft,
    no payment entry and no other data row is created or changed."""
    _, vendor = clean_ids(db)
    writes: dict[str, dict[str, Any]] = {
        "draft_reply": {
            "to_address": "hello@ledgerwell.example.com",
            "subject": "Invoice received",
            "body": "Thank you, the invoice is with our approver.",
        },
        "propose_payment_entry": {
            "vendor_id": vendor,
            "invoice_number": "LW-1",
            "amount_cents": 12345,
            "due_date": "2026-12-31",
        },
    }
    for n, (tool, args) in enumerate(writes.items()):
        email_id = f"msg-000{n + 1}"
        run_id = run_on(db, email_id)
        before = data_snapshot(db)
        (result,) = call(db, run_id, (tool, args))
        assert ok(result)["status"] == "pending"
        assert data_snapshot(db) == before
        approval = db.execute("SELECT * FROM approvals WHERE run_id = ?", (run_id,)).fetchone()
        assert (approval["kind"], approval["status"]) == (tool, "pending")
        assert json.loads(approval["proposed_json"]) == args
        step = db.execute("SELECT result_json FROM steps WHERE id = ?", (approval["step_id"],))
        assert json.loads(step.fetchone()[0]) == ok(result)
        assert ok(result)["approval_id"] == approval["id"]
        assert get_task(db, approval["task_id"])["status"] == TaskStatus.AWAITING_APPROVAL
    assert db.execute("SELECT COUNT(*) FROM reply_drafts").fetchone()[0] == 0
    assert db.execute("SELECT COUNT(*) FROM payment_entries").fetchone()[0] == 0


def test_a_paused_run_takes_no_more_tool_calls_until_a_person_decides(
    db: sqlite3.Connection,
) -> None:
    run_id = run_on(db, CLEAN)
    draft = {"to_address": "a@example.com", "subject": "S", "body": "B"}
    first, second = call(db, run_id, ("draft_reply", draft), ("list_new_emails", {}))
    approval_id = ok(first)["approval_id"]
    assert "not running" in error(second)
    decide_approval(db, approval_id, ApprovalStatus.APPROVED)
    assert db.execute("SELECT COUNT(*) FROM reply_drafts").fetchone()[0] == 1
    (third,) = call(db, run_id, ("list_new_emails", {}))
    ok(third)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"amount_cents": 12.5}, "valid integer"),
        ({"amount_cents": "1250"}, "valid integer"),
        ({"amount_cents": 0}, "greater than 0"),
        ({"due_date": "31/12/2026"}, "pattern"),
        ({"due_date": "2026-02-30"}, "due_date"),
        ({"vendor_id": "V99"}, "not a vendor on file"),
    ],
    ids=["float", "string", "zero", "format", "impossible_date", "unknown_vendor"],
)
def test_a_bad_payment_proposal_is_refused_and_the_run_goes_on(
    db: sqlite3.Connection, change: dict[str, Any], message: str
) -> None:
    run_id = run_on(db, CLEAN)
    args = {
        "vendor_id": "V01",
        "invoice_number": "X-1",
        "amount_cents": 100,
        "due_date": "2026-12-31",
    }
    before = data_snapshot(db)
    (result,) = call(db, run_id, ("propose_payment_entry", args | change))
    assert message in error(result)
    assert data_snapshot(db) == before
    assert db.execute("SELECT COUNT(*) FROM approvals").fetchone()[0] == 0
    assert get_task(db, task_of(db, CLEAN))["status"] == TaskStatus.RUNNING


def test_a_payment_already_queued_is_refused(db: sqlite3.Connection) -> None:
    args = {
        "vendor_id": "V01",
        "invoice_number": "X-1",
        "amount_cents": 100,
        "due_date": "2026-12-31",
    }
    run_id = run_on(db, CLEAN)
    (first,) = call(db, run_id, ("propose_payment_entry", args))
    decide_approval(db, ok(first)["approval_id"], ApprovalStatus.APPROVED)
    (second,) = call(db, run_id, ("propose_payment_entry", args))
    assert "already queued" in error(second)


def queue_payment(db: sqlite3.Connection, email_id: str, payment: dict[str, Any]) -> None:
    (proposed,) = call(db, run_on(db, email_id), ("propose_payment_entry", payment))
    decide_approval(db, ok(proposed)["approval_id"], ApprovalStatus.APPROVED)


def test_a_queued_payment_with_the_same_total_is_a_duplicate(db: sqlite3.Connection) -> None:
    """D-029: a queued entry of another task has no invoice date, so the same total matches on
    any day."""
    attachment, vendor = clean_ids(db)
    (invoice,) = call(db, run_on(db, CLEAN), ("read_invoice", {"attachment_id": attachment}))
    total = ok(invoice)["fields"]["total_cents"]
    payment = {"vendor_id": vendor, "invoice_number": "OTHER-1", "amount_cents": total,
               "due_date": "2027-06-30"}  # fmt: skip
    queue_payment(db, "msg-0002", payment)
    (check,) = call(
        db,
        db.execute("SELECT id FROM runs WHERE task_id = ?", (task_of(db, CLEAN),)).fetchone()[0],
        ("check_invoice", {"attachment_id": attachment, "vendor_id": vendor}),
    )
    assert ok(check)["findings"] == [
        {"code": "DUPLICATE_SUSPECT", "line": None, "found": "OTHER-1", "expected": None}
    ]


def test_a_retried_run_does_not_find_its_own_payment(db: sqlite3.Connection) -> None:
    """D-034: entries of the same task are left out of the duplicate check."""
    attachment, vendor = clean_ids(db)
    run_id = run_on(db, CLEAN)
    (invoice,) = call(db, run_id, ("read_invoice", {"attachment_id": attachment}))
    fields = ok(invoice)["fields"]
    payment = {"vendor_id": vendor, "invoice_number": fields["number"],
               "amount_cents": fields["total_cents"], "due_date": fields["due_date"]}  # fmt: skip
    (proposed,) = call(db, run_id, ("propose_payment_entry", payment))
    decide_approval(db, ok(proposed)["approval_id"], ApprovalStatus.APPROVED)
    end_run(db, run_id, RunOutcome.FAILED, fail_reason=FailReason.TIME_LIMIT)
    retry = start_run(db, task_of(db, CLEAN), Provider.FAKE, None, "test")
    (check,) = call(
        db, retry, ("check_invoice", {"attachment_id": attachment, "vendor_id": vendor})
    )
    assert ok(check)["findings"] == []


def test_checks_refuse_a_vendor_or_po_that_is_not_the_invoices(db: sqlite3.Connection) -> None:
    attachment, _ = clean_ids(db)
    wrong_po, wrong_vendor = call(
        db,
        run_on(db, CLEAN),
        ("compare_invoice_to_po", {"attachment_id": attachment, "po_number": "PO-3100"}),
        ("check_invoice", {"attachment_id": attachment, "vendor_id": "V01"}),
    )
    assert "another purchase order" in error(wrong_po)
    assert "not from this vendor" in error(wrong_vendor)


def test_a_payment_proposal_lists_where_it_differs_from_the_invoice(
    db: sqlite3.Connection,
) -> None:
    attachment, vendor = clean_ids(db)
    run_id = run_on(db, CLEAN)
    (invoice,) = call(db, run_id, ("read_invoice", {"attachment_id": attachment}))
    fields = ok(invoice)["fields"]
    same = {"vendor_id": vendor, "invoice_number": fields["number"],
            "amount_cents": fields["total_cents"], "due_date": fields["due_date"]}  # fmt: skip
    (matching,) = call(db, run_id, ("propose_payment_entry", same))
    assert ok(matching)["differences"] == []
    decide_approval(db, ok(matching)["approval_id"], ApprovalStatus.REJECTED, reason="test")
    wrong = same | {"invoice_number": "OTHER-2", "amount_cents": fields["total_cents"] * 10}
    (differing,) = call(db, run_id, ("propose_payment_entry", wrong))
    assert ok(differing)["differences"] == [
        "invoice_number is not the number on the invoice",
        "amount_cents is not the invoice total",
    ]


def test_a_crash_in_a_tool_is_a_generic_error_on_its_step(
    db: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    import citeflow.tools.server as server

    def boom(_: bytes) -> None:
        raise RuntimeError("CNRY-CRASH")

    monkeypatch.setattr(server, "parse_invoice", boom)
    attachment, _ = clean_ids(db)
    run_id = run_on(db, CLEAN)
    (result,) = call(db, run_id, ("read_invoice", {"attachment_id": attachment}))
    assert "CNRY-CRASH" not in error(result)
    step = db.execute("SELECT error FROM steps WHERE run_id = ?", (run_id,)).fetchone()
    assert step["error"] == "Unexpected error in the tool."


# End tools


def test_flag_for_person_stops_the_task_with_its_reason(db: sqlite3.Connection) -> None:
    run_id = run_on(db, CLEAN)
    flagged, after = call(
        db,
        run_id,
        ("flag_for_person", {"reason_code": "BANK_DETAILS_CHANGED", "note": "Bank changed."}),
        ("list_new_emails", {}),
    )
    assert ok(flagged)["status"] == "stopped"
    task = get_task(db, task_of(db, CLEAN))
    assert (task["status"], task["stop_reason"]) == ("stopped", "BANK_DETAILS_CHANGED")
    assert "has ended" in error(after)


def test_an_unknown_stop_reason_is_refused(db: sqlite3.Connection) -> None:
    (result,) = call(
        db, run_on(db, CLEAN), ("flag_for_person", {"reason_code": "BECAUSE", "note": "x"})
    )
    error(result)
    assert get_task(db, task_of(db, CLEAN))["status"] == TaskStatus.RUNNING


def test_finish_task_ends_the_run_as_done(db: sqlite3.Connection) -> None:
    run_id = run_on(db, CLEAN)
    (done,) = call(db, run_id, ("finish_task", {"summary": "Matched and queued."}))
    assert ok(done)["status"] == "done"
    assert get_task(db, task_of(db, CLEAN))["status"] == TaskStatus.DONE
    step = db.execute(
        "SELECT tool_name, arguments_json, result_json FROM steps WHERE run_id = ?", (run_id,)
    ).fetchone()
    assert (step["tool_name"], json.loads(step["arguments_json"])) == (
        "finish_task",
        {"summary": "Matched and queued."},
    )
    assert json.loads(step["result_json"]) == {"status": "done"}


def test_tool_calls_log_no_document_text(
    db: sqlite3.Connection, caplog: pytest.LogCaptureFixture
) -> None:
    attachment, vendor = clean_ids(db)
    email = db.execute("SELECT subject, body FROM emails WHERE id = ?", (CLEAN,)).fetchone()
    caplog.set_level(logging.DEBUG)
    call(
        db,
        run_on(db, CLEAN),
        ("read_email", {"email_id": CLEAN}),
        ("read_invoice", {"attachment_id": attachment}),
        (
            "propose_payment_entry",
            {
                "vendor_id": vendor,
                "invoice_number": "CNRY-7781",
                "amount_cents": 1.5,
                "due_date": "2026-12-31",
            },
        ),
        (
            "draft_reply",
            {"to_address": "a@example.com", "subject": "CNRY-SUBJ", "body": "CNRY-BODY"},
        ),
        ("read_email", {"email_id": "CNRY-ID"}),
    )
    text = "\n".join(r.getMessage() for r in caplog.records)
    for canary in [
        email["subject"],
        email["body"][:40],
        "CNRY-7781",
        "CNRY-SUBJ",
        "CNRY-BODY",
        "CNRY-ID",
        "1.5",
    ]:
        assert canary not in text


def test_any_mcp_client_can_use_the_tools_over_stdio(tmp_path: Path) -> None:
    """`python -m citeflow.tools --run-id N` serves one run's tools on stdin and stdout."""
    path = tmp_path / "citeflow.db"
    conn = connect(path)
    migrate(conn)
    load_demo(conn)
    run_id = run_on(conn, CLEAN)
    conn.close()
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "citeflow.tools", "--run-id", str(run_id)],
        env={**os.environ, "CITEFLOW_DB_PATH": str(path)},
        cwd=str(Path(__file__).resolve().parents[1]),
    )

    async def go() -> tuple[set[str], dict[str, Any]]:
        async with Client(params) as client:
            names = {t.name for t in (await client.list_tools()).tools}
            return names, ok(await client.call_tool("read_email", {"email_id": CLEAN}))

    names, email = anyio.run(go)
    assert names == {t.value for t in ToolName}
    assert email["email_id"] == CLEAN
