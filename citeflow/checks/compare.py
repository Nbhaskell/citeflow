"""compare_invoice_to_po: an invoice against its purchase order, in code (TRD section 5).

Codes: PRICE_HIGHER, QTY_HIGHER, ITEM_NOT_ON_PO, TOTAL_MISMATCH, PO_CLOSED. A lower price or a
smaller quantity is not a finding: a partial delivery bills less than the PO (D-029).
"""

from dataclasses import dataclass

from citeflow.checks.findings import Finding
from citeflow.checks.parse import ParsedInvoice
from citeflow.models import CheckCode, PoStatus


@dataclass(frozen=True)
class PoLine:
    description: str
    qty: int
    unit_price_cents: int


@dataclass(frozen=True)
class PurchaseOrder:
    number: str
    status: PoStatus
    lines: tuple[PoLine, ...]


def _match(description: str, po: PurchaseOrder) -> int | None:
    """The PO line an invoice line bills. The PDF prints no SKU, so the invoice description must
    be the PO line's description, or that description and a note in parentheses; the longest
    match wins. Whitespace is compared collapsed, as the parser reads it."""
    text = " ".join(description.split())
    matches = []
    for n, line in enumerate(po.lines):
        on_po = " ".join(line.description.split())
        if text == on_po or (text.startswith(on_po + " (") and text.endswith(")")):
            matches.append(n)
    return max(matches, key=lambda n: len(po.lines[n].description), default=None)


def compare_invoice_to_po(invoice: ParsedInvoice, po: PurchaseOrder) -> list[Finding]:
    findings: list[Finding] = []
    if po.status is PoStatus.CLOSED:
        findings.append(Finding(CheckCode.PO_CLOSED, found=po.number))
    billed: dict[int, int] = {}
    for n, line in enumerate(invoice.lines, start=1):
        match = _match(line.description, po)
        if match is None:
            findings.append(Finding(CheckCode.ITEM_NOT_ON_PO, line=n))
            continue
        on_po = po.lines[match]
        if line.unit_price_cents > on_po.unit_price_cents:
            findings.append(
                Finding(
                    CheckCode.PRICE_HIGHER,
                    line=n,
                    found=line.unit_price_cents,
                    expected=on_po.unit_price_cents,
                )
            )
        billed[match] = billed.get(match, 0) + line.qty
    for match, qty in billed.items():  # several invoice lines may bill one PO line
        if qty > po.lines[match].qty:
            line_no = next(
                n
                for n, line in enumerate(invoice.lines, start=1)
                if _match(line.description, po) == match
            )
            findings.append(
                Finding(CheckCode.QTY_HIGHER, line=line_no, found=qty, expected=po.lines[match].qty)
            )
    po_value = sum(line.qty * line.unit_price_cents for line in po.lines)
    if invoice.subtotal_cents > po_value:
        findings.append(
            Finding(CheckCode.TOTAL_MISMATCH, found=invoice.subtotal_cents, expected=po_value)
        )
    return findings
