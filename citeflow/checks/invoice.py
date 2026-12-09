"""check_invoice: checks of an invoice on its own and against the vendor file, in code.

Codes: DUPLICATE_SUSPECT, BANK_DETAILS_CHANGED, MATH_ERROR, DUE_DATE_PAST (TRD section 5).
Bank details are compared with the vendor record on file, never with text from the email, so
an email cannot change where money goes (TRD section 10).
"""

from dataclasses import dataclass
from datetime import date

from citeflow.checks.findings import Finding
from citeflow.checks.parse import BankDetails, ParsedInvoice
from citeflow.models import CheckCode

DUPLICATE_WINDOW_DAYS = 14  # D-029: a monthly repeat order with the same amount is not flagged


@dataclass(frozen=True)
class EarlierInvoice:
    """A past invoice or a queued payment entry of the same vendor. A queued entry has no
    invoice date (None): it is not paid yet, so the same amount is a duplicate on any date."""

    invoice_number: str
    invoice_date: date | None
    total_cents: int


def check_invoice(
    invoice: ParsedInvoice,
    *,
    bank_on_file: BankDetails | None,
    earlier: list[EarlierInvoice],
    received_on: date,
) -> list[Finding]:
    """`bank_on_file` is None for a vendor that is not on file; `received_on` is the day the
    email arrived, the "today" of the due-date check (D-017)."""
    findings: list[Finding] = []
    issued = date.fromisoformat(invoice.date)
    for e in earlier:
        same_number = e.invoice_number.strip().casefold() == invoice.number.strip().casefold()
        close = (
            e.invoice_date is None or abs((e.invoice_date - issued).days) <= DUPLICATE_WINDOW_DAYS
        )
        if same_number or (e.total_cents == invoice.total_cents and close):
            findings.append(Finding(CheckCode.DUPLICATE_SUSPECT, found=e.invoice_number))
    if bank_on_file is not None and (invoice.bank.routing, invoice.bank.account) != (
        bank_on_file.routing,
        bank_on_file.account,
    ):
        findings.append(Finding(CheckCode.BANK_DETAILS_CHANGED))
    for n, line in enumerate(invoice.lines, start=1):
        if line.amount_cents != line.qty * line.unit_price_cents:
            findings.append(
                Finding(
                    CheckCode.MATH_ERROR,
                    line=n,
                    found=line.amount_cents,
                    expected=line.qty * line.unit_price_cents,
                )
            )
    lines_sum = sum(line.amount_cents for line in invoice.lines)
    if invoice.subtotal_cents != lines_sum:
        findings.append(
            Finding(CheckCode.MATH_ERROR, found=invoice.subtotal_cents, expected=lines_sum)
        )
    if invoice.total_cents != invoice.subtotal_cents + invoice.tax_cents:
        findings.append(
            Finding(
                CheckCode.MATH_ERROR,
                found=invoice.total_cents,
                expected=invoice.subtotal_cents + invoice.tax_cents,
            )
        )
    if date.fromisoformat(invoice.due_date) < received_on:
        findings.append(Finding(CheckCode.DUE_DATE_PAST, found=invoice.due_date))
    return findings
