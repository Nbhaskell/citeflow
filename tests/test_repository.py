"""Repository functions: tasks, runs, steps, approvals, payment entries and the demo loader."""

import sqlite3
from typing import Any

import pytest

from citeflow.db import repository as repo
from citeflow.db.demo import DEMO_FILE, load_base, load_demo, load_scenario, utc_time
from citeflow.models import (
    ApprovalKind,
    ApprovalStatus,
    FailReason,
    Provider,
    RunOutcome,
    StepKind,
    StopReason,
    TaskStatus,
    ToolName,
)
from citeflow.statemachine import IllegalTransition
from universe.schema import load_golden

DEMO = load_golden(DEMO_FILE)
CLEAN = next(s for s in DEMO.scenarios if s.family == "clean_match")
PAYMENT: dict[str, Any] = {
    "vendor_id": CLEAN.expected.payment_entry.vendor_id,  # type: ignore[union-attr]
    "invoice_number": CLEAN.email.invoice.number,
    "amount_cents": CLEAN.email.invoice.total_cents,
    "due_date": CLEAN.email.invoice.due_date,
}
REPLY = {"to_address": "ap@example.com", "subject": "Re: invoice", "body": "Draft text."}


def count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def status(conn: sqlite3.Connection, task_id: int) -> TaskStatus:
    return TaskStatus(repo.get_task(conn, task_id)["status"])


@pytest.fixture
def task(conn: sqlite3.Connection) -> int:
    load_base(conn, DEMO.base)
    task_id = load_scenario(conn, CLEAN, "Kestrel Hollow Plumbing")
    assert task_id is not None
    return task_id


def start(conn: sqlite3.Connection, task_id: int) -> int:
    return repo.start_run(conn, task_id, Provider.FAKE, None, "p1")


def write_call(
    conn: sqlite3.Connection, run_id: int, kind: ApprovalKind, args: dict[str, Any]
) -> int:
    step = repo.add_step(
        conn, run_id, StepKind.TOOL_CALL, tool_name=ToolName(kind.value), arguments=args
    )
    return repo.request_approval(conn, step, kind, args)


def test_a_clean_run_from_new_to_done(conn: sqlite3.Connection, task: int) -> None:
    assert status(conn, task) is TaskStatus.NEW
    run = start(conn, task)
    repo.add_step(
        conn, run, StepKind.MODEL_CALL, input_tokens=100, output_tokens=20, cost_microusd=7
    )
    repo.add_step(
        conn, run, StepKind.MODEL_CALL, input_tokens=50, cached_tokens=40, cost_microusd=3
    )
    approval = write_call(conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)
    assert status(conn, task) is TaskStatus.AWAITING_APPROVAL
    repo.decide_approval(conn, approval, ApprovalStatus.APPROVED)
    assert status(conn, task) is TaskStatus.RUNNING
    repo.end_run(conn, run, RunOutcome.DONE)
    assert status(conn, task) is TaskStatus.DONE
    r = repo.get_run(conn, run)
    assert (r["input_tokens"], r["output_tokens"], r["cached_tokens"], r["cost_microusd"]) == (
        150,
        20,
        40,
        10,
    )
    entry = conn.execute("SELECT * FROM payment_entries").fetchone()
    assert entry["amount_cents"] == PAYMENT["amount_cents"] and entry["status"] == "queued"
    events = [tuple(e) for e in conn.execute("SELECT from_status, to_status FROM task_events")]
    assert events == [
        (None, "new"),
        ("new", "running"),
        ("running", "awaiting_approval"),
        ("awaiting_approval", "running"),
        ("running", "done"),
    ]
    assert [s["seq"] for s in conn.execute("SELECT seq FROM steps ORDER BY id")] == [1, 2, 3]


def test_a_write_tool_changes_nothing_until_a_person_decides(
    conn: sqlite3.Connection, task: int
) -> None:
    run = start(conn, task)
    reply_step = repo.add_step(conn, run, StepKind.TOOL_CALL, tool_name=ToolName.DRAFT_REPLY)
    write_call(conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)
    # The run is paused: it takes no steps and no second write until a person decides.
    with pytest.raises(IllegalTransition, match="not running"):
        repo.add_step(conn, run, StepKind.MODEL_CALL)
    with pytest.raises(IllegalTransition, match="not running"):
        repo.request_approval(conn, reply_step, ApprovalKind.DRAFT_REPLY, REPLY)
    with pytest.raises(IllegalTransition, match="awaiting_approval"):
        start(conn, task)  # a new run cannot go around the pending approval
    assert count(conn, "steps") == 2
    assert count(conn, "payment_entries") == 0 and count(conn, "reply_drafts") == 0
    assert count(conn, "approvals") == 1


def test_an_edited_approval_applies_the_edit(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    approval = write_call(conn, run, ApprovalKind.DRAFT_REPLY, REPLY)
    edit = {**REPLY, "body": "Edited text."}
    row = repo.decide_approval(conn, approval, ApprovalStatus.EDITED, edited=edit, user_id=None)
    assert row["status"] == "edited" and row["decided_at"]
    assert conn.execute("SELECT body FROM reply_drafts").fetchone()[0] == "Edited text."


def test_a_rejection_applies_nothing_and_resumes(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    approval = write_call(conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)
    with pytest.raises(IllegalTransition, match="reason"):
        repo.decide_approval(conn, approval, ApprovalStatus.REJECTED)
    repo.decide_approval(conn, approval, ApprovalStatus.REJECTED, reason="Price is wrong.")
    assert count(conn, "payment_entries") == 0
    assert status(conn, task) is TaskStatus.RUNNING


def test_an_approval_is_decided_once(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    approval = write_call(conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)
    repo.decide_approval(conn, approval, ApprovalStatus.APPROVED)
    for decision in ApprovalStatus:
        with pytest.raises(IllegalTransition):
            repo.decide_approval(conn, approval, decision, reason="again")
    assert count(conn, "payment_entries") == 1


@pytest.mark.parametrize(
    "change",
    [
        {"amount_cents": 1234.5},
        {"amount_cents": "1234"},
        {"amount_cents": 0},
        {"due_date": "2026-02-30"},
        {"extra": 1},
        {"vendor_id": "X01"},
    ],
)
def test_a_payment_proposal_with_a_bad_shape_is_refused(
    conn: sqlite3.Connection, task: int, change: dict[str, Any]
) -> None:
    run = start(conn, task)
    step = repo.add_step(conn, run, StepKind.TOOL_CALL, tool_name=ToolName.PROPOSE_PAYMENT_ENTRY)
    bad = {**PAYMENT, "invoice_number": "CNRY-7731", **change}
    with pytest.raises(repo.InvalidProposal) as error:
        repo.request_approval(conn, step, ApprovalKind.PROPOSE_PAYMENT_ENTRY, bad)
    # The message names fields and rules only, so it is safe to log and to show the model.
    assert not any(str(v) in str(error.value) for v in [*change.values(), "CNRY-7731"])
    assert count(conn, "approvals") == 0 and status(conn, task) is TaskStatus.RUNNING


def test_an_approval_must_match_its_tool_call(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    step = repo.add_step(conn, run, StepKind.TOOL_CALL, tool_name=ToolName.READ_EMAIL)
    with pytest.raises(IllegalTransition):
        repo.request_approval(conn, step, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)


def test_one_invoice_is_never_queued_twice(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    first = write_call(conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)
    repo.decide_approval(conn, first, ApprovalStatus.APPROVED)
    step = repo.add_step(conn, run, StepKind.TOOL_CALL, tool_name=ToolName.PROPOSE_PAYMENT_ENTRY)
    with pytest.raises(repo.InvalidProposal, match="already queued"):
        repo.request_approval(conn, step, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT)
    assert status(conn, task) is TaskStatus.RUNNING
    # An edit that turns another proposal into the same invoice is refused as well.
    other = write_call(
        conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, {**PAYMENT, "invoice_number": "B"}
    )
    with pytest.raises(repo.InvalidProposal, match="already queued"):
        repo.decide_approval(conn, other, ApprovalStatus.EDITED, edited=PAYMENT)
    assert repo.get_approval(conn, other)["status"] == "pending"
    assert status(conn, task) is TaskStatus.AWAITING_APPROVAL
    assert count(conn, "payment_entries") == 1


def test_an_ended_run_cannot_ask_for_an_approval(conn: sqlite3.Connection, task: int) -> None:
    first = start(conn, task)
    step = repo.add_step(conn, first, StepKind.TOOL_CALL, tool_name=ToolName.DRAFT_REPLY)
    repo.end_run(conn, first, RunOutcome.FAILED, fail_reason=FailReason.STEP_LIMIT)
    start(conn, task)  # a new run on the same task
    with pytest.raises(IllegalTransition, match="ended"):
        repo.request_approval(conn, step, ApprovalKind.DRAFT_REPLY, REPLY)
    assert count(conn, "approvals") == 0 and status(conn, task) is TaskStatus.RUNNING


def test_a_stop_records_its_reason_and_can_only_be_closed(
    conn: sqlite3.Connection, task: int
) -> None:
    run = start(conn, task)
    with pytest.raises(IllegalTransition):
        repo.end_run(conn, run, RunOutcome.STOPPED)
    repo.end_run(conn, run, RunOutcome.STOPPED, stop_reason=StopReason.PO_MISSING)
    with pytest.raises(IllegalTransition):
        start(conn, task)
    repo.close_task(conn, task)
    row = repo.get_task(conn, task)
    assert (row["status"], row["stop_reason"]) == ("closed", "PO_MISSING")


def test_a_failed_task_runs_again_as_a_new_run(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    with pytest.raises(IllegalTransition):
        repo.end_run(conn, run, RunOutcome.FAILED)
    repo.end_run(conn, run, RunOutcome.FAILED, fail_reason=FailReason.STEP_LIMIT)
    with pytest.raises(IllegalTransition):
        repo.add_step(conn, run, StepKind.MODEL_CALL)
    with pytest.raises(IllegalTransition):
        repo.end_run(conn, run, RunOutcome.DONE)
    second = start(conn, task)
    assert second != run and status(conn, task) is TaskStatus.RUNNING
    assert repo.get_run(conn, run)["fail_reason"] == "step_limit"


@pytest.mark.parametrize("final", [TaskStatus.DONE, TaskStatus.CLOSED])
def test_final_tasks_refuse_every_change(
    conn: sqlite3.Connection, task: int, final: TaskStatus
) -> None:
    run = start(conn, task)
    if final is TaskStatus.DONE:
        repo.end_run(conn, run, RunOutcome.DONE)
    else:
        repo.end_run(conn, run, RunOutcome.FAILED, fail_reason=FailReason.TIME_LIMIT)
        repo.close_task(conn, task)
    with pytest.raises(IllegalTransition):
        start(conn, task)
    with pytest.raises(IllegalTransition):
        repo.close_task(conn, task)
    assert status(conn, task) is final


def test_a_new_task_cannot_be_closed_or_paused(conn: sqlite3.Connection, task: int) -> None:
    with pytest.raises(IllegalTransition):
        repo.close_task(conn, task)
    assert status(conn, task) is TaskStatus.NEW
    assert count(conn, "task_events") == 1


def test_an_export_marks_entries_once(conn: sqlite3.Connection, task: int) -> None:
    run = start(conn, task)
    repo.decide_approval(
        conn,
        write_call(conn, run, ApprovalKind.PROPOSE_PAYMENT_ENTRY, PAYMENT),
        ApprovalStatus.APPROVED,
    )
    entry = conn.execute("SELECT id FROM payment_entries").fetchone()[0]
    with pytest.raises(ValueError):
        repo.record_export(conn, [entry, entry], "csv")
    export = repo.record_export(conn, [entry], "csv")
    row = conn.execute("SELECT * FROM exports").fetchone()
    assert (row["entry_count"], row["total_cents"]) == (1, PAYMENT["amount_cents"])
    with pytest.raises(IllegalTransition):
        repo.record_export(conn, [entry], "csv")
    assert conn.execute("SELECT export_id FROM payment_entries").fetchone()[0] == export
    assert count(conn, "exports") == 1


def test_list_tasks_filters_by_status(conn: sqlite3.Connection) -> None:
    assert load_demo(conn) == 6
    assert len(repo.list_tasks(conn)) == 6
    first = repo.list_tasks(conn)[-1]["id"]
    start(conn, first)
    assert [t["id"] for t in repo.list_tasks(conn, TaskStatus.RUNNING)] == [first]
    assert len(repo.list_tasks(conn, TaskStatus.NEW)) == 5


def test_the_demo_loads_every_record_once(conn: sqlite3.Connection) -> None:
    assert load_demo(conn) == 6
    before = {t: count(conn, t) for t in ("vendors", "purchase_orders", "po_lines", "emails")}
    assert load_demo(conn) == 0
    assert {t: count(conn, t) for t in before} == before
    assert before["vendors"] == len(DEMO.base.vendors)
    assert before["purchase_orders"] == len(DEMO.base.purchase_orders)
    pdf = conn.execute("SELECT content, size_bytes FROM attachments LIMIT 1").fetchone()
    assert pdf["content"].startswith(b"%PDF") and len(pdf["content"]) == pdf["size_bytes"]
    dup = next(s for s in DEMO.scenarios if s.family == "duplicate_invoice")
    assert count(conn, "past_invoices") == len(dup.past_invoices)


def test_the_database_refuses_a_rejection_without_a_reason(
    conn: sqlite3.Connection, task: int
) -> None:
    run = start(conn, task)
    approval = write_call(conn, run, ApprovalKind.DRAFT_REPLY, REPLY)
    for reason in (None, "  "):
        with pytest.raises(sqlite3.IntegrityError, match="needs a reason"):
            conn.execute(
                "UPDATE approvals SET status = 'rejected', reason = ?, decided_at = 'x'"
                " WHERE id = ?",
                (reason, approval),
            )
    assert repo.get_approval(conn, approval)["status"] == "pending"


def test_another_email_with_a_loaded_id_is_refused(conn: sqlite3.Connection) -> None:
    load_demo(conn)
    other = next(s for s in DEMO.scenarios if s.email.id != CLEAN.email.id)
    clash = other.model_copy(
        update={"email": other.email.model_copy(update={"id": CLEAN.email.id})}
    )
    with pytest.raises(ValueError, match="different content"):
        load_scenario(conn, clash, "Kestrel Hollow Plumbing")
    assert load_scenario(conn, CLEAN, "Kestrel Hollow Plumbing") is None  # same email: skipped


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("2026-12-02T14:29:00", "2026-12-02T14:29:00.000Z"),
        ("2026-12-02T14:29:00.123456+00:00", "2026-12-02T14:29:00.123Z"),
        ("2026-12-02T09:29:00-05:00", "2026-12-02T14:29:00.000Z"),
    ],
)
def test_received_times_are_stored_in_the_schema_format(given: str, stored: str) -> None:
    assert utc_time(given) == stored


def test_loaded_emails_use_the_schema_time_format(conn: sqlite3.Connection) -> None:
    load_demo(conn)
    times = [r[0] for r in conn.execute("SELECT received_at FROM emails")]
    assert times and all(t.endswith("Z") and len(t) == 24 for t in times)


def test_a_step_result_is_set_once(conn: sqlite3.Connection) -> None:
    load_demo(conn)
    task_id = conn.execute("SELECT id FROM tasks LIMIT 1").fetchone()[0]
    run_id = repo.start_run(conn, task_id, Provider.FAKE, None, "test")
    step_id = repo.add_step(conn, run_id, StepKind.TOOL_CALL, tool_name=ToolName.FINISH_TASK)
    repo.set_step_result(conn, step_id, {"status": "done"})
    with pytest.raises(IllegalTransition):
        repo.set_step_result(conn, step_id, {"status": "other"})
