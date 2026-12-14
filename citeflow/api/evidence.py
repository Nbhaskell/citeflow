"""The evidence beside a proposal, computed in code from the task's email and invoice, not taken
from the model's words: the invoice fields, the vendor and purchase order on file, and every
check finding. A check that cannot run says why, so the page never shows it as passed.
"""

import sqlite3
from typing import Any

from mcp.server.mcpserver.exceptions import ToolError

from citeflow.checks.parse import InvoiceParseError, parse_invoice
from citeflow.checks.text import suspicious_text
from citeflow.db.repository import NotFound
from citeflow.models import StopReason
from citeflow.tools.server import (
    check_for_vendor,
    compare_with_po,
    email_domain,
    invoice_fields,
    purchase_order_record,
    vendor_record,
)

NO_ATTACHMENT = "The email has no invoice attachment."
UNREADABLE = "The invoice could not be read, so no check ran."
NO_VENDOR = "No vendor on file has the invoice's email domain, so the vendor checks did not run."
MANY_VENDORS = (
    "More than one vendor on file has the invoice's email domain, so the vendor checks did not run."
)
NO_PO_NUMBER = "The invoice names no purchase order, so it was not compared."
PO_NOT_ON_FILE = "The purchase order the invoice names is not on file, so it was not compared."


def _suspicious(where: str) -> dict[str, Any]:
    """`found` names where the text is ("email" or "invoice"); the text itself is not quoted."""
    return {
        "code": StopReason.SUSPICIOUS_TEXT.value,
        "line": None,
        "found": where,
        "expected": None,
    }


def evidence(conn: sqlite3.Connection, task_id: int, email_id: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "invoice": None,
        "vendor": None,
        "purchase_order": None,
        "findings": [],
        "not_checked": [],
    }
    email = conn.execute("SELECT subject, body FROM emails WHERE id = ?", (email_id,)).fetchone()
    if email is not None and suspicious_text(email["subject"] + "\n" + email["body"]):
        out["findings"].append(_suspicious("email"))
    row = conn.execute(
        "SELECT a.content, e.received_at FROM attachments a JOIN emails e ON e.id = a.email_id"
        " WHERE a.email_id = ? ORDER BY a.id LIMIT 1",
        (email_id,),
    ).fetchone()
    if row is None:
        out["not_checked"].append(NO_ATTACHMENT)
        return out
    try:
        inv = parse_invoice(row["content"])
    except InvoiceParseError:
        out["not_checked"].append(UNREADABLE)
        return out
    out["invoice"] = invoice_fields(inv)
    findings = []

    vendors = [
        v
        for v in conn.execute("SELECT * FROM vendors ORDER BY id")
        if email_domain(v["email"]) == email_domain(inv.vendor_email)
    ]
    if len(vendors) == 1:
        out["vendor"] = vendor_record(vendors[0])
        findings += check_for_vendor(conn, inv, row["received_at"], vendors[0]["id"], task_id)
    else:
        out["not_checked"].append(NO_VENDOR if not vendors else MANY_VENDORS)

    if inv.po_number is None:
        out["not_checked"].append(NO_PO_NUMBER)
    else:
        po = conn.execute(
            "SELECT * FROM purchase_orders WHERE number = ?", (inv.po_number,)
        ).fetchone()
        if po is None:
            out["not_checked"].append(PO_NOT_ON_FILE)
        else:
            out["purchase_order"] = purchase_order_record(conn, po)
            try:
                findings += compare_with_po(conn, inv, inv.po_number)
            except (NotFound, ToolError):
                out["not_checked"].append(PO_NOT_ON_FILE)

    if suspicious_text(inv.text):
        out["findings"].append(_suspicious("invoice"))
    out["findings"] += [
        {"code": f.code.value, "line": f.line, "found": f.found, "expected": f.expected}
        for f in findings
    ]
    return out
