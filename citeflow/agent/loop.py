"""The agent loop (docs/TRD.md section 4).

The model decides the next step; the tool server does it. The loop checks the limits and the
spending limit before each model call, validates each tool call's arguments against the listed
schema, and stops when a write tool pauses the run for an approval or when the run ends.

The conversation is rebuilt from the trace (`steps`) before each model call, so a run resumes
after a decision exactly as it would have gone on, and the trace is the only record. A decided
approval goes back to the model as the result of its write tool.

Logs carry ids, statuses and error kinds only, never prompt or document text.
"""

import json
import logging
import sqlite3
import threading
import time
from dataclasses import asdict
from typing import Any

import anyio
from jsonschema import Draft202012Validator
from mcp import Client

from citeflow.agent.prompts import NUDGE, PROMPT_VERSION, SYSTEM_PROMPT, task_message, untrusted
from citeflow.config import Settings
from citeflow.db import now
from citeflow.db.repository import (
    add_step,
    end_run,
    get_run,
    get_task,
    set_tool_reasons,
    start_run,
)
from citeflow.models import (
    ApprovalStatus,
    FailReason,
    RunOutcome,
    StepKind,
    TaskStatus,
    ToolName,
)
from citeflow.providers.base import Message, ModelProvider, ModelReply, ToolCall, ToolSpec
from citeflow.statemachine import IllegalTransition
from citeflow.tools.server import create_server
from citeflow.traces.cost import spent_microusd, usd_to_microusd

log = logging.getLogger("citeflow.agent")

TOOL_NAMES = {t.value for t in ToolName}
WRITE_TOOLS = {ToolName.DRAFT_REPLY, ToolName.PROPOSE_PAYMENT_ENTRY}
REASON_CHARS = 500


def thinking_tail(thinking: str) -> str:
    """The end of the model's reasoning, at most REASON_CHARS, starting at a sentence."""
    thinking = thinking.strip()
    if len(thinking) <= REASON_CHARS:
        return thinking
    tail = thinking[-REASON_CHARS:]
    breaks = [i + 1 for i in (tail.find(". "), tail.find("\n")) if i != -1]
    return "…" + (tail[min(breaks) :] if breaks else tail).lstrip()


UNKNOWN_TOOL = "Unknown tool. Use one of the listed tools."
NOT_RUN = "Not run: an earlier call in the same turn paused or ended the run."
REFUSED_BY_SERVER = "Invalid arguments: the tool server refused them."

# Hosted calls of all runs in this process take turns: the spend check, the call and the record
# of its cost are one step, so two runs cannot both pass the check on the same spend.
# shortcut: one process only; several API workers would need the lock in the database.
_HOSTED_CALL = threading.Lock()


async def start(
    conn: sqlite3.Connection,
    task_id: int,
    provider: ModelProvider,
    settings: Settings,
    user_id: int | None = None,
) -> int:
    """Start a run on a new or failed task and drive it. Returns the run id."""
    run_id = start_run(conn, task_id, provider.name, provider.model, PROMPT_VERSION, user_id)
    await drive(conn, run_id, provider, settings)
    return run_id


async def drive(
    conn: sqlite3.Connection, run_id: int, provider: ModelProvider, settings: Settings
) -> None:
    """Drive a running run until it pauses for an approval or ends. After a decision on its
    approval, the same call resumes it."""
    run = get_run(conn, run_id)
    if not _running(conn, run_id):
        raise IllegalTransition(f"Run {run_id} is not running.")
    if (run["provider"], run["model"]) != (provider.name, provider.model):
        raise ValueError("A run goes on only with the provider and model it started with.")

    try:
        await _drive(conn, run_id, provider, settings)
    except BaseException:
        # A crash or Ctrl+C must not leave the task in `running`, where it could neither run
        # again nor be closed. provider_error is the nearest fail reason.
        if _running(conn, run_id):
            log.warning("run %d: stopped by an error in the loop", run_id)
            _fail(conn, run_id, FailReason.PROVIDER_ERROR)
        raise


async def _drive(
    conn: sqlite3.Connection, run_id: int, provider: ModelProvider, settings: Settings
) -> None:
    async with Client(create_server(conn, run_id)) as client:
        tools = [
            ToolSpec(t.name, t.description or "", t.input_schema)
            for t in (await client.list_tools()).tools
        ]
        validators = {t.name: Draft202012Validator(t.input_schema) for t in tools}

        while _running(conn, run_id):
            locked = False
            try:
                if provider.hosted:
                    with anyio.CancelScope(shield=True):  # a cancel cannot leave it held
                        await anyio.to_thread.run_sync(_HOSTED_CALL.acquire)
                    locked = True
                model_step = await _model_call(conn, run_id, provider, settings, tools)
            finally:
                if locked:
                    _HOSTED_CALL.release()
            if model_step is None:
                return
            step_id, reply, reason = model_step
            if reply.failed:
                log.warning("run %d: model reply unusable", run_id)
                _fail(conn, run_id, FailReason.PROVIDER_ERROR)
                return
            for call in reply.tool_calls:
                await _call_tool(conn, run_id, client, validators, call)
                if not _running(conn, run_id):
                    break  # paused for an approval or ended; later calls are not run
            if reason:
                set_tool_reasons(conn, run_id, step_id, reason)

    log.info(
        "run %d: task is %s", run_id, get_task(conn, get_run(conn, run_id)["task_id"])["status"]
    )


async def _model_call(
    conn: sqlite3.Connection,
    run_id: int,
    provider: ModelProvider,
    settings: Settings,
    tools: list[ToolSpec],
) -> tuple[int, ModelReply, str | None] | None:
    """Check the limits, call the model and record the call. None when the run failed."""
    limit = _limit_reached(conn, run_id, settings)
    messages = conversation(conn, run_id)
    if limit is None and provider.hosted:
        cost = provider.max_cost_microusd(SYSTEM_PROMPT, messages, tools)
        if _over_spend_limit(conn, settings, cost):
            limit = FailReason.SPEND_LIMIT
    if limit is not None:
        _fail(conn, run_id, limit)
        return None

    started = time.monotonic()
    try:
        reply = await anyio.to_thread.run_sync(provider.complete, SYSTEM_PROMPT, messages, tools)
    except Exception as error:  # any provider failure ends the run, not the process
        log.warning("run %d: model call failed (%s)", run_id, type(error).__name__)
        _fail(conn, run_id, FailReason.PROVIDER_ERROR)
        return None
    # qwen3 often calls tools with no text; the end of its reasoning says why.
    reason = reply.text[:REASON_CHARS] or thinking_tail(reply.thinking) or None
    step_id = add_step(
        conn,
        run_id,
        StepKind.MODEL_CALL,
        reason=reason,
        result={
            "text": reply.text,
            "tool_calls": [asdict(c) for c in reply.tool_calls],
            "raw": reply.raw,
        },
        error=reply.failed,
        input_tokens=reply.input_tokens,
        output_tokens=reply.output_tokens,
        cached_tokens=reply.cached_tokens,
        cost_microusd=reply.cost_microusd,
        duration_ms=int((time.monotonic() - started) * 1000),
    )
    return step_id, reply, reason


async def _call_tool(
    conn: sqlite3.Connection,
    run_id: int,
    client: Client,
    validators: dict[str, Draft202012Validator],
    call: ToolCall,
) -> None:
    """Validate and run one tool call. Every call to a known tool leaves exactly one step; a call
    to an unknown tool is kept only in its model call step."""
    if call.name not in TOOL_NAMES or call.name not in validators:
        return
    tool = ToolName(call.name)
    error = argument_error(validators[call.name], call.arguments)
    if error is None:
        before = _last_seq(conn, run_id)
        await client.call_tool(call.name, call.arguments)
        if _last_seq(conn, run_id) != before:
            return
        error = REFUSED_BY_SERVER  # refused by the SDK before it reached the tool
    add_step(
        conn, run_id, StepKind.TOOL_CALL, tool_name=tool, arguments=call.arguments, error=error
    )


def argument_error(validator: Draft202012Validator, arguments: Any) -> str | None:
    """A message that names fields and rules only, never the values the model sent."""
    if not isinstance(arguments, dict):
        return "Invalid arguments: they must be a JSON object."
    problems = []
    for e in sorted(validator.iter_errors(arguments), key=lambda e: [str(p) for p in e.path]):
        if e.validator == "required":
            missing = [f for f in e.validator_value if f not in e.instance]
            problems.append("missing " + ", ".join(missing))
        elif e.validator == "additionalProperties":
            problems.append("fields that are not in the schema")
        else:
            field = "/".join(str(p) for p in e.path) or "arguments"
            problems.append(f"{field} fails rule '{e.validator}'")
    return "Invalid arguments: " + "; ".join(problems) if problems else None


def conversation(conn: sqlite3.Connection, run_id: int) -> list[Message]:
    """The messages for the next model call, rebuilt from the task and the run's steps."""
    task = get_task(conn, get_run(conn, run_id)["task_id"])
    email = conn.execute(
        "SELECT id, from_name, from_address, subject, received_at FROM emails WHERE id = ?",
        (task["email_id"],),
    ).fetchone()
    attachments = conn.execute(
        "SELECT id FROM attachments WHERE email_id = ? ORDER BY id", (task["email_id"],)
    ).fetchall()
    messages: list[Message] = [
        {
            "role": "user",
            "content": task_message(
                {
                    "email_id": email["id"],
                    "from_name": email["from_name"],
                    "from_address": email["from_address"],
                    "subject": email["subject"],
                    "received_at": email["received_at"],
                    "attachment_ids": [a["id"] for a in attachments],
                }
            ),
        }
    ]
    steps = conn.execute("SELECT * FROM steps WHERE run_id = ? ORDER BY seq", (run_id,)).fetchall()
    i = 0
    while i < len(steps):
        step = steps[i]
        i += 1
        if step["kind"] != StepKind.MODEL_CALL:
            continue
        data = json.loads(step["result_json"])
        calls = [ToolCall(**c) for c in data["tool_calls"]]
        messages.append(
            {"role": "assistant", "content": data["text"], "tool_calls": calls, "raw": data["raw"]}
        )
        tool_steps = []
        while i < len(steps) and steps[i]["kind"] == StepKind.TOOL_CALL:
            tool_steps.append(steps[i])
            i += 1
        known = iter(tool_steps)
        for call in calls:
            if call.name not in TOOL_NAMES:
                content, is_error = UNKNOWN_TOOL, True
            else:
                tool_step = next(known, None)
                content, is_error = (
                    (NOT_RUN, True) if tool_step is None else _tool_result(conn, tool_step)
                )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.id,
                    "name": call.name,
                    "content": content,
                    "is_error": is_error,
                }
            )
        if not calls:
            messages.append({"role": "user", "content": NUDGE})
    return messages


def _tool_result(conn: sqlite3.Connection, step: sqlite3.Row) -> tuple[str, bool]:
    if step["error"]:
        return f"Error: {step['error']}", True
    result = json.loads(step["result_json"])
    if step["tool_name"] in WRITE_TOOLS:
        approval = conn.execute(
            "SELECT * FROM approvals WHERE step_id = ?", (step["id"],)
        ).fetchone()
        if approval is not None and approval["status"] != ApprovalStatus.PENDING:
            # `differences` was about the proposal; the person's decision replaces it.
            result = {k: v for k, v in result.items() if k != "differences"}
            result["status"] = approval["status"]
            if approval["status"] == ApprovalStatus.REJECTED:
                result["reason"] = approval["reason"]
            else:
                result["applied"] = json.loads(approval["final_json"] or approval["proposed_json"])
    return untrusted(result), False


def _running(conn: sqlite3.Connection, run_id: int) -> bool:
    run = get_run(conn, run_id)
    return run["outcome"] is None and get_task(conn, run["task_id"])["status"] == TaskStatus.RUNNING


def _last_seq(conn: sqlite3.Connection, run_id: int) -> int:
    return int(
        conn.execute(
            "SELECT COALESCE(MAX(seq), 0) FROM steps WHERE run_id = ?", (run_id,)
        ).fetchone()[0]
    )


def _limit_reached(conn: sqlite3.Connection, run_id: int, settings: Settings) -> FailReason | None:
    """Model calls, tokens and active time (the sum of step durations, so a pause for an
    approval does not count) of the run so far. The model always gets one call to read a
    decision, so a limit never ends a run between a decided action and the model."""
    last = conn.execute(
        "SELECT tool_name, error FROM steps WHERE run_id = ? ORDER BY seq DESC LIMIT 1", (run_id,)
    ).fetchone()
    if last and last["tool_name"] in WRITE_TOOLS and last["error"] is None:
        return None
    calls, ms = conn.execute(
        "SELECT COUNT(*) FILTER (WHERE kind = ?), COALESCE(SUM(duration_ms), 0) FROM steps"
        " WHERE run_id = ?",
        (StepKind.MODEL_CALL, run_id),
    ).fetchone()
    run = get_run(conn, run_id)
    if calls >= settings.max_steps:
        return FailReason.STEP_LIMIT
    if run["input_tokens"] + run["output_tokens"] >= settings.max_tokens:
        return FailReason.TOKEN_LIMIT
    if ms >= settings.max_seconds * 1000:
        return FailReason.TIME_LIMIT
    return None


def _over_spend_limit(conn: sqlite3.Connection, settings: Settings, next_call: int) -> bool:
    """True when the next hosted call, at its most, would pass the daily or the total limit."""
    today = now()[:10] + "T00:00:00.000Z"
    return spent_microusd(conn, today) + next_call > usd_to_microusd(
        settings.spend_limit_daily_usd
    ) or spent_microusd(conn) + next_call > usd_to_microusd(settings.spend_limit_total_usd)


def _fail(conn: sqlite3.Connection, run_id: int, reason: FailReason) -> None:
    end_run(conn, run_id, RunOutcome.FAILED, fail_reason=reason)
    log.info("run %d failed: %s", run_id, reason.value)
