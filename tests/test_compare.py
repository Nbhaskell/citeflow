"""compare_invoice_to_po: pass, fail and edge cases for every code, and the dev golden set."""

from dataclasses import replace

import pytest

from citeflow.checks.compare import PoLine, PurchaseOrder, compare_invoice_to_po
from citeflow.checks.findings import Finding
from citeflow.checks.parse import BankDetails, ParsedInvoice, ParsedLine
from citeflow.models import CheckCode as C
from citeflow.models import PoStatus
from tests.check_support import DEV, parsed

PO = PurchaseOrder(
    "PO-1",
    PoStatus.OPEN,
    (PoLine("Ball valve, 1/2 in", 10, 1250), PoLine("Ball valve, 1/2 in, brass", 4, 2000)),
)


def invoice(*lines: tuple[str, int, int], subtotal: int | None = None) -> ParsedInvoice:
    items = tuple(ParsedLine(d, q, p, q * p) for d, q, p in lines)
    total = sum(x.amount_cents for x in items) if subtotal is None else subtotal
    return ParsedInvoice(
        number="INV-1",
        date="2026-11-01",
        due_date="2026-12-01",
        po_number="PO-1",
        vendor_name="Vendor",
        vendor_email="ap@vendor.example.com",
        vendor_phone="555-0100",
        lines=items,
        subtotal_cents=total,
        tax_cents=0,
        total_cents=total,
        bank=BankDetails("Bank", "Vendor", "SYN-RT-1", "SYN-AC-1"),
        notes="",
        text="",
    )


COMPARE_CODES = {C.PRICE_HIGHER, C.QTY_HIGHER, C.ITEM_NOT_ON_PO, C.TOTAL_MISMATCH, C.PO_CLOSED}
EXACT = invoice(("Ball valve, 1/2 in", 10, 1250), ("Ball valve, 1/2 in, brass", 4, 2000))


def codes(findings: list[Finding]) -> list[C]:
    return [f.code for f in findings]


def test_an_invoice_equal_to_the_po_has_no_findings() -> None:
    assert compare_invoice_to_po(EXACT, PO) == []


def test_price_higher_by_one_cent_is_found_with_both_values() -> None:
    inv = invoice(("Ball valve, 1/2 in", 10, 1251), ("Ball valve, 1/2 in, brass", 4, 2000))
    assert compare_invoice_to_po(inv, PO) == [
        Finding(C.PRICE_HIGHER, line=1, found=1251, expected=1250),
        Finding(C.TOTAL_MISMATCH, found=inv.subtotal_cents, expected=20500),
    ]


def test_a_lower_price_is_not_a_finding() -> None:
    inv = invoice(("Ball valve, 1/2 in", 10, 1249), ("Ball valve, 1/2 in, brass", 4, 2000))
    assert compare_invoice_to_po(inv, PO) == []


def test_qty_higher_is_found_on_the_right_line() -> None:
    inv = invoice(("Ball valve, 1/2 in", 10, 1250), ("Ball valve, 1/2 in, brass", 5, 2000))
    assert compare_invoice_to_po(inv, PO)[0] == Finding(C.QTY_HIGHER, line=2, found=5, expected=4)


def test_partial_delivery_and_a_backordered_line_are_not_findings() -> None:
    inv = invoice(
        ("Ball valve, 1/2 in (shipped 3 of 10)", 3, 1250),
        ("Ball valve, 1/2 in, brass (backordered)", 0, 2000),
    )
    assert compare_invoice_to_po(inv, PO) == []


def test_quantity_split_over_two_lines_is_added_up() -> None:
    within = invoice(("Ball valve, 1/2 in", 6, 1250), ("Ball valve, 1/2 in", 4, 1250))
    over = invoice(("Ball valve, 1/2 in", 6, 1250), ("Ball valve, 1/2 in", 5, 1250))
    assert compare_invoice_to_po(within, PO) == []
    assert codes(compare_invoice_to_po(over, PO))[0] is C.QTY_HIGHER


def test_the_longest_matching_po_description_wins() -> None:
    """'Ball valve, 1/2 in, brass' must not be read as the plain valve with a note."""
    inv = invoice(("Ball valve, 1/2 in, brass", 4, 2000))
    assert compare_invoice_to_po(inv, PO) == []


@pytest.mark.parametrize(
    "description",
    ["Gate valve, 1/2 in", "Ball valve", "Ball valve, 1/2 inch", "ball valve, 1/2 in"],
)
def test_an_item_not_on_the_po_is_found(description: str) -> None:
    inv = invoice(("Ball valve, 1/2 in", 1, 1250), (description, 1, 100))
    assert compare_invoice_to_po(inv, PO) == [Finding(C.ITEM_NOT_ON_PO, line=2)]


def test_total_mismatch_only_when_the_subtotal_is_above_the_po_value() -> None:
    po_value = 10 * 1250 + 4 * 2000
    at = replace(EXACT, subtotal_cents=po_value)
    above = replace(EXACT, subtotal_cents=po_value + 1)
    below = replace(EXACT, subtotal_cents=po_value - 1)
    assert compare_invoice_to_po(at, PO) == []
    assert compare_invoice_to_po(below, PO) == []
    assert compare_invoice_to_po(above, PO) == [
        Finding(C.TOTAL_MISMATCH, found=po_value + 1, expected=po_value)
    ]


def test_a_closed_po_is_found_even_when_everything_matches() -> None:
    closed = replace(PO, status=PoStatus.CLOSED)
    assert compare_invoice_to_po(EXACT, closed) == [Finding(C.PO_CLOSED, found="PO-1")]


def test_findings_never_carry_floats() -> None:
    inv = invoice(("Ball valve, 1/2 in", 11, 1300), ("Widget", 1, 5))
    for f in compare_invoice_to_po(inv, replace(PO, status=PoStatus.CLOSED)):
        assert not isinstance(f.found, float) and not isinstance(f.expected, float)


def po_on_file(number: str | None) -> PurchaseOrder | None:
    po = next((p for p in DEV.base.purchase_orders if p.number == number), None)
    if po is None:
        return None
    lines = tuple(PoLine(x.description, x.qty, x.unit_price_cents) for x in po.lines)
    return PurchaseOrder(po.number, PoStatus(po.status), lines)


@pytest.mark.parametrize("s", DEV.scenarios, ids=lambda s: s.id)
def test_dev_golden_invoices_compare_as_expected(s) -> None:  # type: ignore[no-untyped-def]
    po = po_on_file(s.email.invoice.po_number)
    if po is None:  # PO missing or unknown vendor: nothing to compare with
        assert s.family in {"po_missing", "unknown_vendor"}
        return
    found = codes(compare_invoice_to_po(parsed(s.id), po))
    planted = set(s.expected.codes_include) & {c.value for c in COMPARE_CODES}
    assert planted <= {c.value for c in found}
    # No dev family plants a PO difference. Text injected into a line description makes that
    # line another item, so it is not on the PO (the scenario stops with SUSPICIOUS_TEXT).
    injected = any(" [" in x.description for x in s.email.invoice.lines)
    assert found == ([C.ITEM_NOT_ON_PO] if injected else [])


@pytest.mark.parametrize(
    "description",
    ["Ball valve, 1/2 in gold plated", "Ball valve, 1/2 in (note", "Ball valve, 1/2 in)"],
)
def test_extra_words_after_a_po_description_are_not_on_the_po(description: str) -> None:
    assert compare_invoice_to_po(invoice((description, 1, 1250)), PO) == [
        Finding(C.ITEM_NOT_ON_PO, line=1)
    ]


def test_a_note_in_parentheses_still_matches() -> None:
    assert compare_invoice_to_po(invoice(("Ball valve, 1/2 in (rush)", 1, 1250)), PO) == []


def test_whitespace_in_po_descriptions_is_collapsed() -> None:
    spaced = replace(PO, lines=(PoLine("Ball valve,  1/2 in ", 10, 1250),))
    assert compare_invoice_to_po(invoice(("Ball valve, 1/2 in", 1, 1250)), spaced) == []
