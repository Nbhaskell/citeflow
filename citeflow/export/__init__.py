"""Payment entry CSV export: the only way a payment entry leaves the app (CLAUDE.md rule 1).

Nothing here pays or posts. The CSV follows RFC 4180 (comma separated, CRLF line ends, double
quotes where needed, UTF-8 without a byte order mark). Every text cell is neutralized against
spreadsheet formulas, because invoice numbers come from untrusted invoices. Amounts are decimal
strings made from integer cents.
"""

import csv
import io
import sqlite3

from citeflow.db import transaction
from citeflow.db.repository import record_export

COLUMNS = (
    "entry_id",
    "task_id",
    "vendor_id",
    "vendor_name",
    "invoice_number",
    "amount",
    "currency",
    "due_date",
)
# A cell that starts with one of these is read as a formula by spreadsheet programs.
_FORMULA_STARTS = ("=", "+", "-", "@", "\t", "\r")
_CONTROL = {c: None for c in [*range(0, 9), 11, 12, *range(14, 32), 127]}


class NothingToExport(Exception):
    """No payment entry is queued."""


def neutralize(value: str) -> str:
    """A text cell that a spreadsheet shows as text: control characters dropped, and a quote put
    in front of anything that would start a formula (also after leading spaces)."""
    clean = value.translate(_CONTROL)
    if clean.lstrip(" ").startswith(_FORMULA_STARTS):
        return "'" + clean
    return clean


def amount(cents: int) -> str:
    """Cents as a plain decimal string: 157670 -> "1576.70"."""
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def render(rows: list[sqlite3.Row]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, quoting=csv.QUOTE_MINIMAL, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for r in rows:
        writer.writerow(
            [
                r["id"],
                r["task_id"],
                neutralize(r["vendor_id"]),
                neutralize(r["vendor_name"]),
                neutralize(r["invoice_number"]),
                amount(r["amount_cents"]),
                "USD",
                r["due_date"],
            ]
        )
    return buffer.getvalue()


def export_queued(conn: sqlite3.Connection, user_id: int | None) -> tuple[int, str]:
    """Write every queued payment entry to one CSV, store it and mark the entries exported.
    Returns the export id and the CSV. An exported entry is never exported again."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT p.*, v.name AS vendor_name FROM payment_entries p"
            " JOIN vendors v ON v.id = p.vendor_id WHERE p.status = 'queued' ORDER BY p.id"
        ).fetchall()
        if not rows:
            raise NothingToExport("No payment entry is queued.")
        content = render(rows)
        export_id = record_export(conn, [r["id"] for r in rows], content, user_id)
    return export_id, content
