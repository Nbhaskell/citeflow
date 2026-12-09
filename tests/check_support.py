"""Helpers that turn golden scenarios into the inputs of the checks. SYNTHETIC TEST DATA."""

from functools import cache
from pathlib import Path

from citeflow.checks.parse import ParsedInvoice, parse_invoice
from universe.render import render_invoice_pdf
from universe.schema import GoldenFile, Invoice, Scenario, load_golden

ROOT = Path(__file__).resolve().parents[1]
DEV: GoldenFile = load_golden(ROOT / "eval" / "golden" / "dev.json")
BILL_TO = "Kestrel Hollow Plumbing"


def render(invoice: Invoice) -> bytes:
    return render_invoice_pdf(invoice, BILL_TO)


@cache
def parsed(scenario_id: str) -> ParsedInvoice:
    return parse_invoice(render(scenario(scenario_id).email.invoice))


def scenario(scenario_id: str) -> Scenario:
    return next(s for s in DEV.scenarios if s.id == scenario_id)
