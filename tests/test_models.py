"""Enums are defined once. They must match the schema document, the database CHECKs and the
golden-file literals."""

import re
import sqlite3
import typing
from enum import StrEnum
from pathlib import Path

from citeflow import models
from universe import schema as golden

SCHEMA_DOC = Path(__file__).resolve().parents[1] / "docs" / "BACKEND_SCHEMA.md"

# Which enumeration each CHECK (column IN (...)) holds.
COLUMNS: dict[tuple[str, str], str] = {
    ("users", "role"): "user_role",
    ("purchase_orders", "status"): "po_status",
    ("past_invoices", "status"): "past_invoice_status",
    ("tasks", "status"): "task_status",
    ("tasks", "stop_reason"): "stop_reason",
    ("task_events", "from_status"): "task_status",
    ("task_events", "to_status"): "task_status",
    ("runs", "provider"): "provider",
    ("runs", "outcome"): "run_outcome",
    ("runs", "fail_reason"): "fail_reason",
    ("steps", "kind"): "step_kind",
    ("steps", "tool_name"): "tool_name",
    ("approvals", "kind"): "approval_kind",
    ("approvals", "status"): "approval_status",
    ("payment_entries", "status"): "payment_status",
}


def values(enum: type[StrEnum]) -> set[str]:
    return {m.value for m in enum}


def doc_enums() -> dict[str, list[str]]:
    text = SCHEMA_DOC.read_text(encoding="utf-8")
    section = text.split("## 1. Enumerations", 1)[1].split("## 2. Tables", 1)[0]
    return {
        m.group(1): re.findall(r"`([^`]+)`", m.group(2))
        for m in re.finditer(r"^\| `(\w+)` \| (.+) \|$", section, re.M)
    }


def db_checks(conn: sqlite3.Connection) -> dict[tuple[str, str], set[str]]:
    found: dict[tuple[str, str], set[str]] = {}
    for table in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'table'"):
        for m in re.finditer(r"CHECK\s*\(\s*(\w+)\s+IN\s*\(([^)]*)\)\s*\)", table["sql"]):
            found[(table["name"], m.group(1))] = set(re.findall(r"'([^']*)'", m.group(2)))
    return found


def test_enums_match_the_schema_document_in_order() -> None:
    docs = doc_enums()
    assert set(docs) == set(models.ENUMS)
    for name, enum in models.ENUMS.items():
        assert docs[name] == [m.value for m in enum], name


def test_every_check_constraint_matches_its_enum(conn: sqlite3.Connection) -> None:
    checks = db_checks(conn)
    assert set(checks) == set(COLUMNS)
    for column, name in COLUMNS.items():
        assert checks[column] == values(models.ENUMS[name]), column


def test_code_enums_match_the_golden_file_literals() -> None:
    assert values(models.StopReason) == set(typing.get_args(golden.StopReason))
    assert values(models.CheckCode) == set(typing.get_args(golden.CheckCode))
    assert values(models.ToolName) == set(typing.get_args(golden.Tool))
    assert values(models.ApprovalKind) < values(models.ToolName)
