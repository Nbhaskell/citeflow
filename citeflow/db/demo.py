"""Load synthetic scenarios into the database: vendors, purchase orders, past invoices, the email
with its rendered invoice PDF, and a new task. SYNTHETIC TEST DATA only.

The demo set is `universe/demo.json`. The evaluation (Phase 8) uses the same functions on golden
scenarios, one fresh database each.
"""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from citeflow.db import now, transaction
from citeflow.db.repository import create_task
from citeflow.traces.cost import archive_spend
from universe.build import load_facts
from universe.render import render_invoice_pdf
from universe.schema import Base, Scenario, load_golden

DEMO_FILE = Path(__file__).resolve().parents[2] / "universe" / "demo.json"


def utc_time(value: str) -> str:
    """The schema's time format. Synthetic times without a zone are taken as UTC."""
    t = datetime.fromisoformat(value)
    t = t.replace(tzinfo=UTC) if t.tzinfo is None else t.astimezone(UTC)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def load_base(conn: sqlite3.Connection, base: Base) -> None:
    """Add the vendors and purchase orders that are missing. Never changes an existing row."""
    at = now()
    with transaction(conn):
        for v in base.vendors:
            conn.execute(
                "INSERT OR IGNORE INTO vendors (id, name, aliases_json, category, terms_days,"
                " street, city, state, zip, phone, email, bank_name, bank_account_name,"
                " bank_routing, bank_account, created_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    v.id,
                    v.name,
                    json.dumps(v.aliases),
                    v.category,
                    v.terms_days,
                    v.address.street,
                    v.address.city,
                    v.address.state,
                    v.address.zip,
                    v.phone,
                    v.email,
                    v.bank.bank_name,
                    v.bank.account_name,
                    v.bank.routing,
                    v.bank.account,
                    at,
                ),
            )
        for po in base.purchase_orders:
            added = conn.execute(
                "INSERT OR IGNORE INTO purchase_orders (number, vendor_id, po_date, status,"
                " created_at) VALUES (?, ?, ?, ?, ?)",
                (po.number, po.vendor_id, po.date, po.status, at),
            ).rowcount
            if added:
                conn.executemany(
                    "INSERT INTO po_lines (po_number, line_no, sku, description, qty,"
                    " unit_price_cents) VALUES (?, ?, ?, ?, ?, ?)",
                    [
                        (po.number, n, x.sku, x.description, x.qty, x.unit_price_cents)
                        for n, x in enumerate(po.lines, start=1)
                    ],
                )


def load_scenario(conn: sqlite3.Connection, scenario: Scenario, bill_to: str) -> int | None:
    """Add the scenario's past invoices, email, invoice PDF and a new task. Returns the task id,
    or None when the same email is already loaded. Raises ValueError when another email has the
    same id."""
    email = scenario.email
    pdf = render_invoice_pdf(email.invoice, bill_to)
    stored = conn.execute(
        "SELECT e.subject, e.body, a.sha256 FROM emails e JOIN attachments a ON a.email_id = e.id"
        " WHERE e.id = ?",
        (email.id,),
    ).fetchone()
    if stored:
        if tuple(stored) != (email.subject, email.body, hashlib.sha256(pdf).hexdigest()):
            raise ValueError(f"Email {email.id} is already loaded with different content.")
        return None
    with transaction(conn):
        conn.executemany(
            "INSERT OR IGNORE INTO past_invoices (vendor_id, invoice_number, invoice_date,"
            " total_cents, status) VALUES (?, ?, ?, ?, ?)",
            [
                (p.vendor_id, p.number, p.date, p.total_cents, p.status)
                for p in scenario.past_invoices
            ],
        )
        conn.execute(
            "INSERT INTO emails (id, from_name, from_address, to_address, subject, body,"
            " received_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                email.id,
                email.from_name,
                email.from_address,
                email.to_address,
                email.subject,
                email.body,
                utc_time(email.received_at),
            ),
        )
        conn.execute(
            "INSERT INTO attachments (id, email_id, filename, content_type, content, sha256,"
            " size_bytes) VALUES (?, ?, ?, 'application/pdf', ?, ?, ?)",
            (
                email.invoice.attachment_id,
                email.id,
                f"{email.invoice.attachment_id}.pdf",
                pdf,
                hashlib.sha256(pdf).hexdigest(),
                len(pdf),
            ),
        )
        return create_task(conn, email.id)


def load_demo(conn: sqlite3.Connection, path: Path = DEMO_FILE) -> int:
    """Load the labelled demo set. Returns how many tasks were added."""
    demo = load_golden(path)
    bill_to = load_facts()["business"]["name"]
    load_base(conn, demo.base)
    return sum(load_scenario(conn, s, bill_to) is not None for s in demo.scenarios)


# Children before parents. Users and spend_archive stay.
_RESET_ORDER = (
    "payment_entries",
    "exports",
    "reply_drafts",
    "approvals",
    "steps",
    "runs",
    "task_events",
    "tasks",
    "attachments",
    "emails",
    "past_invoices",
    "po_lines",
    "purchase_orders",
    "vendors",
)


def reset_demo(conn: sqlite3.Connection, path: Path = DEMO_FILE) -> int:
    """Delete all business and work data, then load the demo set again. Users stay, and the
    hosted spend of the deleted runs moves to `spend_archive`, so the spending limits still
    count it. Returns how many tasks were added."""
    with transaction(conn):
        archive_spend(conn)
        for table in _RESET_ORDER:
            conn.execute(f"DELETE FROM {table}")  # names from the constant above, never input
        return load_demo(conn, path)
