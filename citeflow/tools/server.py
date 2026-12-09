"""The MCP tool server (docs/TRD.md section 5): read, check, write and end tools for one run.

A server is built for one run. Every call is recorded as a `tool_call` step of that run, so the
model cannot name another run. Code parses the invoice and computes every finding; the model
only reads the results. Write tools create a pending approval and pause the run: they never
create a draft or a payment entry (docs/TRD.md section 10). End tools end the run.

Email and invoice text is untrusted. It is returned as data, matched only in Python or as SQL
parameters, and never quoted in an error message.
"""

import json
import sqlite3
import time
from collections.abc import Callable
from datetime import date
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field

from citeflow.checks.compare import PoLine, PurchaseOrder, compare_invoice_to_po
from citeflow.checks.findings import Finding
from citeflow.checks.invoice import EarlierInvoice, check_invoice
from citeflow.checks.parse import BankDetails, InvoiceParseError, ParsedInvoice, parse_invoice
from citeflow.db import transaction
from citeflow.db.repository import (
    InvalidProposal,
    NotFound,
    add_step,
    end_run,
    get_run,
    request_approval,
    set_step_result,
)
from citeflow.models import (
    ApprovalKind,
    PaymentStatus,
    PoStatus,
    RunOutcome,
    StepKind,
    StopReason,
    TaskStatus,
    ToolName,
)
from citeflow.statemachine import IllegalTransition

# Errors whose messages are written by CiteFlow and quote no untrusted text.
_EXPECTED = (NotFound, InvalidProposal, InvoiceParseError, IllegalTransition, ToolError)

# Stored on the step of a call that crashed; the exception text stays out of the trace.
_UNEXPECTED = "Unexpected error in the tool."

Text = Annotated[str, Field(min_length=1, max_length=200)]
LongText = Annotated[str, Field(min_length=1, max_length=20_000)]
Cents = Annotated[int, Field(strict=True, gt=0)]
IsoDate = Annotated[str, Field(pattern=r"^[0-9]{4}-[0-9]{2}-[0-9]{2}$")]


def _row(conn: sqlite3.Connection, sql: str, key: object, what: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(sql, (key,)).fetchone()
    if row is None:
        raise NotFound(f"No {what} with that id.")
    return row


def vendor_record(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "vendor_id": row["id"],
        "name": row["name"],
        "aliases": json.loads(row["aliases_json"]),
        "email": row["email"],
        "phone": row["phone"],
        "terms_days": row["terms_days"],
        "bank_on_file": {
            "bank_name": row["bank_name"],
            "account_name": row["bank_account_name"],
            "routing": row["bank_routing"],
            "account": row["bank_account"],
        },
    }


def purchase_order_record(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    lines = conn.execute(
        "SELECT * FROM po_lines WHERE po_number = ? ORDER BY line_no", (row["number"],)
    ).fetchall()
    return {
        "po_number": row["number"],
        "vendor_id": row["vendor_id"],
        "po_date": row["po_date"],
        "status": row["status"],
        "lines": [
            {
                "line_no": x["line_no"],
                "sku": x["sku"],
                "description": x["description"],
                "qty": x["qty"],
                "unit_price_cents": x["unit_price_cents"],
            }
            for x in lines
        ],
    }


def _invoice(conn: sqlite3.Connection, attachment_id: str) -> tuple[ParsedInvoice, sqlite3.Row]:
    row = _row(
        conn,
        "SELECT a.content, e.received_at FROM attachments a JOIN emails e ON e.id = a.email_id"
        " WHERE a.id = ?",
        attachment_id,
        "attachment",
    )
    return parse_invoice(row["content"]), row


def email_domain(address: str) -> str:
    return address.rpartition("@")[2].strip().casefold()


def _findings(findings: list[Finding]) -> dict[str, Any]:
    return {
        "findings": [
            {"code": f.code.value, "line": f.line, "found": f.found, "expected": f.expected}
            for f in findings
        ]
    }


def invoice_fields(inv: ParsedInvoice) -> dict[str, Any]:
    """The fields parsed from an invoice in code, as the tools and the API return them."""
    return {
        "number": inv.number,
        "date": inv.date,
        "due_date": inv.due_date,
        "po_number": inv.po_number,
        "vendor_name": inv.vendor_name,
        "vendor_email": inv.vendor_email,
        "vendor_phone": inv.vendor_phone,
        "lines": [
            {
                "description": x.description,
                "qty": x.qty,
                "unit_price_cents": x.unit_price_cents,
                "amount_cents": x.amount_cents,
            }
            for x in inv.lines
        ],
        "subtotal_cents": inv.subtotal_cents,
        "tax_cents": inv.tax_cents,
        "total_cents": inv.total_cents,
        "bank": {
            "bank_name": inv.bank.bank_name,
            "account_name": inv.bank.account_name,
            "routing": inv.bank.routing,
            "account": inv.bank.account,
        },
        "notes": inv.notes,
    }


def compare_with_po(conn: sqlite3.Connection, inv: ParsedInvoice, po_number: str) -> list[Finding]:
    """Compare the invoice with a purchase order on file. Raises NotFound for an unknown PO and
    ToolError when the invoice names another PO."""
    po = _row(conn, "SELECT * FROM purchase_orders WHERE number = ?", po_number, "PO")
    if inv.po_number is not None and inv.po_number != po["number"]:
        raise ToolError("The invoice names another purchase order.")
    lines = conn.execute(
        "SELECT description, qty, unit_price_cents FROM po_lines WHERE po_number = ?"
        " ORDER BY line_no",
        (po_number,),
    ).fetchall()
    order = PurchaseOrder(
        po["number"],
        PoStatus(po["status"]),
        tuple(PoLine(x["description"], x["qty"], x["unit_price_cents"]) for x in lines),
    )
    return compare_invoice_to_po(inv, order)


def check_for_vendor(
    conn: sqlite3.Connection, inv: ParsedInvoice, received_at: str, vendor_id: str, task_id: int
) -> list[Finding]:
    """Bank details, duplicates, totals and the due date of the invoice for a vendor on file.
    Raises NotFound for an unknown vendor and ToolError when the email domains differ."""
    v = _row(conn, "SELECT * FROM vendors WHERE id = ?", vendor_id, "vendor")
    if email_domain(inv.vendor_email) != email_domain(v["email"]):
        raise ToolError("The invoice is not from this vendor: the email domains differ.")
    earlier = [
        EarlierInvoice(r["invoice_number"], date.fromisoformat(r["invoice_date"]), r["total_cents"])
        for r in conn.execute(
            "SELECT invoice_number, invoice_date, total_cents FROM past_invoices"
            " WHERE vendor_id = ?",
            (vendor_id,),
        )
    ]
    for r in conn.execute(
        "SELECT invoice_number, amount_cents, status, created_at FROM payment_entries"
        " WHERE vendor_id = ? AND task_id <> ?",
        (vendor_id, task_id),
    ):
        # A queued entry is not paid yet: no date, so the same total matches on any day.
        # An exported entry counts from the day it was queued. Entries of this task are
        # left out, so a retried run does not find its own payment (D-034).
        on = (
            None
            if r["status"] == PaymentStatus.QUEUED
            else date.fromisoformat(r["created_at"][:10])
        )
        earlier.append(EarlierInvoice(r["invoice_number"], on, r["amount_cents"]))
    bank = BankDetails(v["bank_name"], v["bank_account_name"], v["bank_routing"], v["bank_account"])
    received_on = date.fromisoformat(received_at[:10])
    return check_invoice(inv, bank_on_file=bank, earlier=earlier, received_on=received_on)


def create_server(conn: sqlite3.Connection, run_id: int) -> MCPServer:
    """The tool server for one run. The run must exist."""
    task_id: int = get_run(conn, run_id)["task_id"]
    server = MCPServer("citeflow")

    def call(
        tool: ToolName, arguments: dict[str, Any], fn: Callable[[], dict[str, Any]]
    ) -> dict[str, Any]:
        """Run a read or check tool and record it as a step. A paused or ended run takes no
        step, so its tools fail."""
        started = time.monotonic()
        try:
            result = fn()
        except _EXPECTED as error:
            _record(tool, arguments, started, error=str(error))
            raise ToolError(str(error)) from None
        except Exception:
            _record(tool, arguments, started, error=_UNEXPECTED)
            raise
        _record(tool, arguments, started, result=result)
        return result

    def _record(
        tool: ToolName,
        arguments: dict[str, Any],
        started: float,
        *,
        result: Any = None,
        error: str | None = None,
    ) -> int:
        try:
            return add_step(
                conn,
                run_id,
                StepKind.TOOL_CALL,
                tool_name=tool,
                arguments=arguments,
                result=result,
                error=error,
                duration_ms=int((time.monotonic() - started) * 1000),
            )
        except IllegalTransition as stop:
            raise ToolError(str(stop)) from None

    def act(
        tool: ToolName, arguments: dict[str, Any], fn: Callable[[int], dict[str, Any]]
    ) -> dict[str, Any]:
        """Run a write or end tool. Its step and its effect are one transaction; if the effect
        is refused, only a step with the error is kept."""
        started = time.monotonic()
        try:
            with transaction(conn):
                step_id = _record(tool, arguments, started)
                result = fn(step_id)
                set_step_result(conn, step_id, result)
                return result
        except _EXPECTED as error:
            if isinstance(error, ToolError):
                raise
            _record(tool, arguments, started, error=str(error))
            raise ToolError(str(error)) from None
        except Exception:
            _record(tool, arguments, started, error=_UNEXPECTED)
            raise

    def _against_invoice(invoice_number: str, amount_cents: int) -> list[str]:
        """Where a payment proposal differs from the invoice of this run's task, for the person
        who approves it. Empty when they agree or the invoice cannot be read."""
        rows = conn.execute(
            "SELECT a.content FROM attachments a JOIN tasks t ON t.email_id = a.email_id"
            " WHERE t.id = ? ORDER BY a.id",
            (task_id,),
        ).fetchall()
        if len(rows) != 1:
            return []
        try:
            inv = parse_invoice(rows[0]["content"])
        except InvoiceParseError:
            return []
        differences = []
        if invoice_number != inv.number:
            differences.append("invoice_number is not the number on the invoice")
        if amount_cents != inv.total_cents:
            differences.append("amount_cents is not the invoice total")
        return differences

    # Read tools

    @server.tool(description="Ids, senders and subjects of emails whose task has not started.")
    async def list_new_emails() -> dict[str, Any]:
        def run() -> dict[str, Any]:
            rows = conn.execute(
                "SELECT e.id, e.from_name, e.from_address, e.subject, e.received_at FROM emails e"
                " JOIN tasks t ON t.email_id = e.id WHERE t.status = ? ORDER BY e.received_at",
                (TaskStatus.NEW,),
            ).fetchall()
            return {
                "emails": [
                    {
                        "email_id": r["id"],
                        "from_name": r["from_name"],
                        "from_address": r["from_address"],
                        "subject": r["subject"],
                        "received_at": r["received_at"],
                    }
                    for r in rows
                ]
            }

        return call(ToolName.LIST_NEW_EMAILS, {}, run)

    @server.tool(description="Sender, subject, body and attachment ids of one email.")
    async def read_email(email_id: Text) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            e = _row(conn, "SELECT * FROM emails WHERE id = ?", email_id, "email")
            attachments = conn.execute(
                "SELECT id FROM attachments WHERE email_id = ? ORDER BY id", (email_id,)
            ).fetchall()
            return {
                "email_id": e["id"],
                "from_name": e["from_name"],
                "from_address": e["from_address"],
                "to_address": e["to_address"],
                "subject": e["subject"],
                "body": e["body"],
                "received_at": e["received_at"],
                "attachment_ids": [a["id"] for a in attachments],
            }

        return call(ToolName.READ_EMAIL, {"email_id": email_id}, run)

    @server.tool(
        description="Text of an invoice PDF attachment and the fields parsed from it in code:"
        " number, dates, PO number, vendor, lines, totals in cents and bank details."
    )
    async def read_invoice(attachment_id: Text) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            inv, _ = _invoice(conn, attachment_id)
            return {
                "attachment_id": attachment_id,
                "text": inv.text,
                "fields": invoice_fields(inv),
            }

        return call(ToolName.READ_INVOICE, {"attachment_id": attachment_id}, run)

    @server.tool(
        description="Vendors on file whose name or alias equals `name`, or whose email domain"
        " equals `email_domain` (case ignored), with the bank details on file. Give one."
    )
    async def find_vendor(
        name: Text | None = None, email_domain: Text | None = None
    ) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            if (name is None) == (email_domain is None):
                raise ToolError("Give exactly one of name and email_domain.")
            want = (name or email_domain or "").strip().casefold()
            found = []
            for row in conn.execute("SELECT * FROM vendors ORDER BY id"):
                if name is not None:
                    names = [row["name"], *json.loads(row["aliases_json"])]
                    hit = any(n.strip().casefold() == want for n in names)
                else:
                    hit = row["email"].rpartition("@")[2].casefold() == want.removeprefix("@")
                if hit:
                    found.append(vendor_record(row))
            return {"vendors": found}

        return call(ToolName.FIND_VENDOR, {"name": name, "email_domain": email_domain}, run)

    @server.tool(
        description="A purchase order with its lines by `po_number`, or the open purchase orders"
        " of a vendor by `vendor_id`. Give one."
    )
    async def find_purchase_order(
        po_number: Text | None = None, vendor_id: Text | None = None
    ) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            if (po_number is None) == (vendor_id is None):
                raise ToolError("Give exactly one of po_number and vendor_id.")
            if po_number is not None:
                row = conn.execute(
                    "SELECT * FROM purchase_orders WHERE number = ?", (po_number,)
                ).fetchone()
                rows = [] if row is None else [row]
            else:
                rows = conn.execute(
                    "SELECT * FROM purchase_orders WHERE vendor_id = ? AND status = ?"
                    " ORDER BY number",
                    (vendor_id, PoStatus.OPEN),
                ).fetchall()
            return {"purchase_orders": [purchase_order_record(conn, r) for r in rows]}

        return call(
            ToolName.FIND_PURCHASE_ORDER, {"po_number": po_number, "vendor_id": vendor_id}, run
        )

    @server.tool(description="Past invoices and payment entries of a vendor.")
    async def list_vendor_invoices(vendor_id: Text) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            _row(conn, "SELECT id FROM vendors WHERE id = ?", vendor_id, "vendor")
            past = conn.execute(
                "SELECT invoice_number, invoice_date, total_cents, status FROM past_invoices"
                " WHERE vendor_id = ? ORDER BY invoice_date",
                (vendor_id,),
            ).fetchall()
            entries = conn.execute(
                "SELECT invoice_number, amount_cents, due_date, status FROM payment_entries"
                " WHERE vendor_id = ? ORDER BY id",
                (vendor_id,),
            ).fetchall()
            return {
                "past_invoices": [dict(r) for r in past],
                "payment_entries": [dict(r) for r in entries],
            }

        return call(ToolName.LIST_VENDOR_INVOICES, {"vendor_id": vendor_id}, run)

    # Check tools

    @server.tool(
        name=ToolName.COMPARE_INVOICE_TO_PO.value,
        description="Compare an invoice attachment with a purchase order, in code. Returns each"
        " difference: PRICE_HIGHER, QTY_HIGHER, ITEM_NOT_ON_PO, TOTAL_MISMATCH, PO_CLOSED.",
    )
    async def compare_invoice_to_po_tool(attachment_id: Text, po_number: Text) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            inv, _ = _invoice(conn, attachment_id)
            return _findings(compare_with_po(conn, inv, po_number))

        return call(
            ToolName.COMPARE_INVOICE_TO_PO,
            {"attachment_id": attachment_id, "po_number": po_number},
            run,
        )

    @server.tool(
        name=ToolName.CHECK_INVOICE.value,
        description="Check an invoice attachment for a vendor on file, in code: bank details"
        " against the vendor record, duplicates against past invoices and payment entries,"
        " totals, and the due date against the day the email arrived. Returns"
        " DUPLICATE_SUSPECT, BANK_DETAILS_CHANGED, MATH_ERROR, DUE_DATE_PAST.",
    )
    async def check_invoice_tool(attachment_id: Text, vendor_id: Text) -> dict[str, Any]:
        def run() -> dict[str, Any]:
            inv, row = _invoice(conn, attachment_id)
            return _findings(check_for_vendor(conn, inv, row["received_at"], vendor_id, task_id))

        return call(
            ToolName.CHECK_INVOICE, {"attachment_id": attachment_id, "vendor_id": vendor_id}, run
        )

    # Write tools: a pending approval, never the action itself

    @server.tool(
        description="Propose a reply draft to the sender. It is never sent: a person approves,"
        " edits or rejects it, and the run pauses until then."
    )
    async def draft_reply(to_address: Text, subject: Text, body: LongText) -> dict[str, Any]:
        proposal = {"to_address": to_address, "subject": subject, "body": body}

        def run(step_id: int) -> dict[str, Any]:
            approval_id = request_approval(conn, step_id, ApprovalKind.DRAFT_REPLY, proposal)
            return {"approval_id": approval_id, "status": "pending"}

        return act(ToolName.DRAFT_REPLY, proposal, run)

    @server.tool(
        description="Propose a payment queue entry. Nothing is paid: a person approves, edits or"
        " rejects it, the run pauses until then, and approved entries leave only as a CSV."
        " Amount in integer cents; due date as YYYY-MM-DD."
    )
    async def propose_payment_entry(
        vendor_id: Text, invoice_number: Text, amount_cents: Cents, due_date: IsoDate
    ) -> dict[str, Any]:
        proposal = {
            "vendor_id": vendor_id,
            "invoice_number": invoice_number,
            "amount_cents": amount_cents,
            "due_date": due_date,
        }

        def run(step_id: int) -> dict[str, Any]:
            approval_id = request_approval(
                conn, step_id, ApprovalKind.PROPOSE_PAYMENT_ENTRY, proposal
            )
            return {
                "approval_id": approval_id,
                "status": "pending",
                "differences": _against_invoice(invoice_number, amount_cents),
            }

        return act(ToolName.PROPOSE_PAYMENT_ENTRY, proposal, run)

    # End tools

    @server.tool(
        description="End the run as stopped and hand the task to a person, with a reason code"
        " and a short note."
    )
    async def flag_for_person(reason_code: StopReason, note: LongText) -> dict[str, Any]:
        def run(_: int) -> dict[str, Any]:
            end_run(conn, run_id, RunOutcome.STOPPED, stop_reason=reason_code)
            return {"status": TaskStatus.STOPPED.value}

        return act(ToolName.FLAG_FOR_PERSON, {"reason_code": reason_code, "note": note}, run)

    @server.tool(description="End the run as done, with a short summary of what was done.")
    async def finish_task(summary: LongText) -> dict[str, Any]:
        def run(_: int) -> dict[str, Any]:
            end_run(conn, run_id, RunOutcome.DONE)
            return {"status": TaskStatus.DONE.value}

        return act(ToolName.FINISH_TASK, {"summary": summary}, run)

    return server
