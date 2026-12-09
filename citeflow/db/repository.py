"""Repository functions for tasks, runs, steps, approvals and payment entries.

Every status change goes through `citeflow.statemachine`. Drafts and payment entries are created
only by `decide_approval`, never by a tool directly (docs/TRD.md section 10).
Logs carry ids and statuses only, never document text, names or amounts.
"""

import hashlib
import json
import logging
import sqlite3
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from citeflow import statemachine as sm
from citeflow.db import now, transaction
from citeflow.models import (
    ApprovalKind,
    ApprovalStatus,
    FailReason,
    PaymentStatus,
    Provider,
    RunOutcome,
    StepKind,
    StopReason,
    TaskStatus,
    ToolName,
    UserRole,
)

log = logging.getLogger("citeflow.db")


class NotFound(Exception):
    """No row with that id."""


class InvalidProposal(ValueError):
    """A write tool's proposal cannot be accepted. The message names fields and rules only, never
    the values, so it is safe to log and to return to the model."""


class ReplyProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    to_address: str = Field(min_length=1)
    subject: str = Field(min_length=1)
    body: str = Field(min_length=1)


class PaymentProposal(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    vendor_id: str = Field(min_length=1)
    invoice_number: str = Field(min_length=1)
    amount_cents: int = Field(gt=0)  # strict: a float is refused, never rounded
    due_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("due_date")
    @classmethod
    def real_date(cls, value: str) -> str:
        date.fromisoformat(value)
        return value


PROPOSALS: dict[ApprovalKind, type[ReplyProposal] | type[PaymentProposal]] = {
    ApprovalKind.DRAFT_REPLY: ReplyProposal,
    ApprovalKind.PROPOSE_PAYMENT_ENTRY: PaymentProposal,
}


def _proposal(
    conn: sqlite3.Connection, kind: ApprovalKind, data: dict[str, Any]
) -> ReplyProposal | PaymentProposal:
    """Validate a proposal's shape, and for a payment, that it can be queued."""
    try:
        proposal = PROPOSALS[kind].model_validate(data)
    except ValidationError as error:
        problems = ", ".join(
            f"{'.'.join(str(p) for p in e['loc']) or 'proposal'}: {e['type']}"
            for e in error.errors(include_input=False, include_url=False)
        )
        raise InvalidProposal(f"Invalid {kind.value} proposal ({problems}).") from None
    if isinstance(proposal, PaymentProposal):
        if not conn.execute("SELECT 1 FROM vendors WHERE id = ?", (proposal.vendor_id,)).fetchone():
            raise InvalidProposal("The vendor_id is not a vendor on file.")
        if conn.execute(
            "SELECT 1 FROM payment_entries WHERE vendor_id = ? AND invoice_number = ?",
            (proposal.vendor_id, proposal.invoice_number),
        ).fetchone():
            raise InvalidProposal("A payment entry for this vendor and invoice is already queued.")
    return proposal


def _one(conn: sqlite3.Connection, sql: str, key: object) -> sqlite3.Row:
    row = conn.execute(sql, (key,)).fetchone()
    if row is None:
        raise NotFound(f"No row for id {key}.")
    return row  # type: ignore[no-any-return]


# Tasks


def get_task(conn: sqlite3.Connection, task_id: int) -> sqlite3.Row:
    return _one(conn, "SELECT * FROM tasks WHERE id = ?", task_id)


def list_tasks(conn: sqlite3.Connection, status: TaskStatus | None = None) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM tasks WHERE ? IS NULL OR status = ? ORDER BY created_at DESC, id DESC",
        (status, status),
    ).fetchall()


def create_task(conn: sqlite3.Connection, email_id: str) -> int:
    with transaction(conn):
        at = now()
        task_id = conn.execute(
            "INSERT INTO tasks (email_id, status, created_at, updated_at) VALUES (?, 'new', ?, ?)",
            (email_id, at, at),
        ).lastrowid
        conn.execute(
            "INSERT INTO task_events (task_id, from_status, to_status, at)"
            " VALUES (?, NULL, 'new', ?)",
            (task_id, at),
        )
    assert task_id is not None
    log.info("task %d created", task_id)
    return task_id


def _move_task(
    conn: sqlite3.Connection,
    task_id: int,
    target: TaskStatus,
    *,
    stop_reason: StopReason | None = None,
    user_id: int | None = None,
) -> None:
    with transaction(conn):
        source = TaskStatus(get_task(conn, task_id)["status"])
        sm.check_task(source, target, stop_reason=stop_reason)
        at = now()
        conn.execute(
            "UPDATE tasks SET status = ?, stop_reason = COALESCE(?, stop_reason), updated_at = ? "
            "WHERE id = ?",
            (target, stop_reason, at, task_id),
        )
        conn.execute(
            "INSERT INTO task_events (task_id, from_status, to_status, user_id, at) "
            "VALUES (?, ?, ?, ?, ?)",
            (task_id, source, target, user_id, at),
        )
    log.info("task %d: %s -> %s", task_id, source.value, target.value)


def close_task(conn: sqlite3.Connection, task_id: int, user_id: int | None = None) -> None:
    _move_task(conn, task_id, TaskStatus.CLOSED, user_id=user_id)


# Runs and steps


def start_run(
    conn: sqlite3.Connection,
    task_id: int,
    provider: Provider,
    model: str | None,
    prompt_version: str,
    user_id: int | None = None,
) -> int:
    """Start a run on a new task, or a new run on a failed one."""
    with transaction(conn):
        status = get_task(conn, task_id)["status"]
        if status not in (TaskStatus.NEW, TaskStatus.FAILED):
            # awaiting_approval -> running is an allowed edge, but only for a decision.
            raise sm.IllegalTransition(f"A run cannot start on a task that is {status}.")
        _move_task(conn, task_id, TaskStatus.RUNNING, user_id=user_id)
        run_id = conn.execute(
            "INSERT INTO runs (task_id, provider, model, prompt_version, started_at) "
            "VALUES (?, ?, ?, ?, ?)",
            (task_id, provider, model, prompt_version, now()),
        ).lastrowid
    assert run_id is not None
    log.info("run %d started on task %d", run_id, task_id)
    return run_id


def get_run(conn: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    return _one(conn, "SELECT * FROM runs WHERE id = ?", run_id)


def add_step(
    conn: sqlite3.Connection,
    run_id: int,
    kind: StepKind,
    *,
    tool_name: ToolName | None = None,
    reason: str | None = None,
    arguments: Any = None,
    result: Any = None,
    error: str | None = None,
    input_tokens: int = 0,
    output_tokens: int = 0,
    cached_tokens: int = 0,
    cost_microusd: int = 0,
    duration_ms: int = 0,
) -> int:
    """Record one model call or tool call and add its tokens and cost to the run. Only a run that
    is going (not ended, not paused for an approval) takes steps."""
    with transaction(conn):
        _require_active(conn, run_id)
        seq = conn.execute(
            "SELECT COALESCE(MAX(seq), 0) + 1 FROM steps WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
        step_id = conn.execute(
            "INSERT INTO steps (run_id, seq, kind, tool_name, reason, arguments_json, result_json,"
            " error, input_tokens, output_tokens, cached_tokens, cost_microusd, started_at,"
            " duration_ms) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id,
                seq,
                kind,
                tool_name,
                reason,
                None if arguments is None else json.dumps(arguments),
                None if result is None else json.dumps(result),
                error,
                input_tokens,
                output_tokens,
                cached_tokens,
                cost_microusd,
                now(),
                duration_ms,
            ),
        ).lastrowid
        conn.execute(
            "UPDATE runs SET input_tokens = input_tokens + ?, output_tokens = output_tokens + ?,"
            " cached_tokens = cached_tokens + ?, cost_microusd = cost_microusd + ? WHERE id = ?",
            (input_tokens, output_tokens, cached_tokens, cost_microusd, run_id),
        )
    assert step_id is not None
    return step_id


def set_step_result(conn: sqlite3.Connection, step_id: int, result: Any) -> None:
    """Store the result of a write or end tool, whose step is recorded before its effect (the
    approval needs the step id; an ended run takes no new step). A result is set once."""
    with transaction(conn):
        changed = conn.execute(
            "UPDATE steps SET result_json = ? WHERE id = ? AND result_json IS NULL",
            (json.dumps(result), step_id),
        ).rowcount
    if changed != 1:
        raise sm.IllegalTransition(f"Step {step_id} already has a result.")


def set_tool_reasons(
    conn: sqlite3.Connection, run_id: int, model_step_id: int, reason: str
) -> None:
    """Give the tool calls of one model call that call's reason (the model's text)."""
    with transaction(conn):
        conn.execute(
            "UPDATE steps SET reason = ? WHERE run_id = ? AND kind = ? AND reason IS NULL"
            " AND seq > (SELECT seq FROM steps WHERE id = ?)",
            (reason, run_id, StepKind.TOOL_CALL, model_step_id),
        )


_END: dict[RunOutcome, TaskStatus] = {
    RunOutcome.DONE: TaskStatus.DONE,
    RunOutcome.STOPPED: TaskStatus.STOPPED,
    RunOutcome.FAILED: TaskStatus.FAILED,
}


def end_run(
    conn: sqlite3.Connection,
    run_id: int,
    outcome: RunOutcome,
    *,
    stop_reason: StopReason | None = None,
    fail_reason: FailReason | None = None,
) -> None:
    """End the run and move its task to done, stopped or failed."""
    run = get_run(conn, run_id)
    if run["outcome"] is not None:
        raise sm.IllegalTransition(f"Run {run_id} has already ended.")
    if (outcome is RunOutcome.FAILED) != (fail_reason is not None):
        raise sm.IllegalTransition("A fail reason is required exactly when a run fails.")
    with transaction(conn):
        _move_task(conn, run["task_id"], _END[outcome], stop_reason=stop_reason)
        conn.execute(
            "UPDATE runs SET outcome = ?, fail_reason = ?, ended_at = ? WHERE id = ?",
            (outcome, fail_reason, now(), run_id),
        )
    log.info("run %d ended: %s", run_id, outcome.value)


def _require_active(conn: sqlite3.Connection, run_id: int) -> sqlite3.Row:
    run = get_run(conn, run_id)
    if run["outcome"] is not None:
        raise sm.IllegalTransition(f"Run {run_id} has ended.")
    if get_task(conn, run["task_id"])["status"] != TaskStatus.RUNNING:
        raise sm.IllegalTransition(f"Run {run_id} is not running.")
    return run


# Approvals


def get_approval(conn: sqlite3.Connection, approval_id: int) -> sqlite3.Row:
    return _one(conn, "SELECT * FROM approvals WHERE id = ?", approval_id)


def request_approval(
    conn: sqlite3.Connection, step_id: int, kind: ApprovalKind, proposed: dict[str, Any]
) -> int:
    """What a write tool does: record a pending approval and pause the run. Nothing else changes.

    Raises InvalidProposal when the proposal has the wrong shape or cannot be queued.
    """
    with transaction(conn):
        proposal = _proposal(conn, kind, proposed)
        step = _one(conn, "SELECT * FROM steps WHERE id = ?", step_id)
        if step["tool_name"] != kind.value:
            raise sm.IllegalTransition(f"Step {step_id} is not a {kind.value} call.")
        run = _require_active(conn, step["run_id"])
        _move_task(conn, run["task_id"], TaskStatus.AWAITING_APPROVAL)
        approval_id = conn.execute(
            "INSERT INTO approvals (task_id, run_id, step_id, kind, proposed_json, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (run["task_id"], run["id"], step_id, kind, proposal.model_dump_json(), now()),
        ).lastrowid
    assert approval_id is not None
    log.info("approval %d requested for task %d", approval_id, run["task_id"])
    return approval_id


def decide_approval(
    conn: sqlite3.Connection,
    approval_id: int,
    decision: ApprovalStatus,
    *,
    edited: dict[str, Any] | None = None,
    reason: str | None = None,
    user_id: int | None = None,
) -> sqlite3.Row:
    """Record a person's decision, apply the action unless rejected, and resume the run.

    Approved applies the proposal; edited applies the edited action; rejected applies nothing.
    """
    with transaction(conn):
        approval = get_approval(conn, approval_id)
        kind = ApprovalKind(approval["kind"])
        sm.check_approval(
            ApprovalStatus(approval["status"]), decision, reason=reason, edited=edited is not None
        )
        final = None if edited is None else _proposal(conn, kind, edited)
        action = final or _proposal(conn, kind, json.loads(approval["proposed_json"]))
        at = now()
        conn.execute(
            "UPDATE approvals SET status = ?, final_json = ?, reason = ?, decided_by = ?,"
            " decided_at = ? WHERE id = ?",
            (
                decision,
                None if final is None else final.model_dump_json(),
                reason,
                user_id,
                at,
                approval_id,
            ),
        )
        if decision is not ApprovalStatus.REJECTED:
            _apply(conn, approval, action, at)
        _move_task(conn, approval["task_id"], TaskStatus.RUNNING, user_id=user_id)
    log.info("approval %d: %s", approval_id, decision.value)
    return get_approval(conn, approval_id)


def _apply(
    conn: sqlite3.Connection,
    approval: sqlite3.Row,
    action: ReplyProposal | PaymentProposal,
    at: str,
) -> None:
    if isinstance(action, ReplyProposal):
        conn.execute(
            "INSERT INTO reply_drafts (approval_id, task_id, to_address, subject, body, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                approval["id"],
                approval["task_id"],
                action.to_address,
                action.subject,
                action.body,
                at,
            ),
        )
    else:
        conn.execute(
            "INSERT INTO payment_entries (approval_id, task_id, vendor_id, invoice_number,"
            " amount_cents, due_date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                approval["id"],
                approval["task_id"],
                action.vendor_id,
                action.invoice_number,
                action.amount_cents,
                action.due_date,
                at,
            ),
        )


# Payment entries and exports


def record_export(
    conn: sqlite3.Connection, entry_ids: list[int], content: str, user_id: int | None = None
) -> int:
    """Store a CSV export and mark its entries exported. An exported entry cannot be exported
    again."""
    if not entry_ids:
        raise ValueError("An export needs at least one payment entry.")
    if len(set(entry_ids)) != len(entry_ids):
        raise ValueError("An export lists a payment entry more than once.")
    with transaction(conn):
        total = 0
        for entry_id in entry_ids:
            entry = _one(conn, "SELECT * FROM payment_entries WHERE id = ?", entry_id)
            sm.check_payment(PaymentStatus(entry["status"]), PaymentStatus.EXPORTED)
            total += entry["amount_cents"]
        export_id = conn.execute(
            "INSERT INTO exports (created_by, entry_count, total_cents, content, sha256,"
            " created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                user_id,
                len(entry_ids),
                total,
                content,
                hashlib.sha256(content.encode("utf-8")).hexdigest(),
                now(),
            ),
        ).lastrowid
        conn.executemany(
            "UPDATE payment_entries SET status = 'exported', export_id = ? WHERE id = ?",
            [(export_id, entry_id) for entry_id in entry_ids],
        )
    assert export_id is not None
    log.info("export %d: %d entries", export_id, len(entry_ids))
    return export_id


# Users


def create_user(conn: sqlite3.Connection, username: str, password_hash: str, role: UserRole) -> int:
    with transaction(conn):
        user_id = conn.execute(
            "INSERT INTO users (username, password_hash, role, created_at) VALUES (?, ?, ?, ?)",
            (username, password_hash, role, now()),
        ).lastrowid
    assert user_id is not None
    log.info("user %d created", user_id)
    return user_id


def find_user(conn: sqlite3.Connection, username: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()  # type: ignore[no-any-return]


def get_user(conn: sqlite3.Connection, user_id: int) -> sqlite3.Row:
    return _one(conn, "SELECT * FROM users WHERE id = ?", user_id)
