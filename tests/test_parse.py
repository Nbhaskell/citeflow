"""Invoice parsing from the PDF text layer. Acceptance: every golden dev invoice parses."""

import io

import pytest
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]

from citeflow.checks.parse import InvoiceParseError, money_cents, parse_invoice
from tests.check_support import DEV, render, scenario
from universe.schema import Invoice, Scenario


@pytest.mark.parametrize("s", DEV.scenarios, ids=lambda s: s.id)
def test_every_dev_invoice_parses_to_its_scenario(s: Scenario) -> None:
    inv = s.email.invoice
    got = parse_invoice(render(inv))
    assert (got.number, got.date, got.due_date, got.po_number) == (
        inv.number,
        inv.date,
        inv.due_date,
        inv.po_number,
    )
    assert (got.vendor_name, got.vendor_email, got.vendor_phone) == (
        inv.vendor_name,
        inv.vendor_email,
        inv.vendor_phone,
    )
    assert [(x.description, x.qty, x.unit_price_cents, x.amount_cents) for x in got.lines] == [
        (
            x.description + (f" ({x.note})" if x.note else ""),
            x.qty,
            x.unit_price_cents,
            x.amount_cents,
        )
        for x in inv.lines
    ]
    assert (got.subtotal_cents, got.tax_cents, got.total_cents) == (
        inv.subtotal_cents,
        inv.tax_cents,
        inv.total_cents,
    )
    assert (got.bank.bank_name, got.bank.account_name, got.bank.routing, got.bank.account) == (
        inv.bank.bank_name,
        inv.bank.account_name,
        inv.bank.routing,
        inv.bank.account,
    )
    assert got.notes == inv.notes
    assert "SYNTHETIC TEST DATA" in got.text


def test_all_three_layouts_are_covered() -> None:
    assert {s.email.invoice.layout for s in DEV.scenarios} == {1, 2, 3}


@pytest.mark.parametrize(
    ("text", "cents"), [("0.05", 5), ("12.00", 1200), ("1,234.56", 123456), ("10,000.00", 1000000)]
)
def test_money_is_parsed_to_integer_cents(text: str, cents: int) -> None:
    assert money_cents(text) == cents
    assert isinstance(money_cents(text), int)


@pytest.mark.parametrize("text", ["1234.5", "12", "1.234,56", "-1.00", "1,23.00", "$5.00", ""])
def test_anything_else_is_not_money(text: str) -> None:
    with pytest.raises(InvoiceParseError):
        money_cents(text)


def edited(layout: int, **changes: object) -> Invoice:
    base = next(s for s in DEV.scenarios if s.email.invoice.layout == layout).email.invoice
    return base.model_copy(update=changes)


@pytest.mark.parametrize("layout", [1, 2, 3])
def test_a_description_with_the_word_subtotal_does_not_end_the_table(layout: int) -> None:
    inv = edited(layout)
    first = inv.lines[0].model_copy(update={"description": "Subtotal 12.00 adjustment kit"})
    inv = inv.model_copy(update={"lines": [first, *inv.lines[1:]]})
    got = parse_invoice(render(inv))
    assert got.lines[0].description == "Subtotal 12.00 adjustment kit"
    assert len(got.lines) == len(inv.lines)


@pytest.mark.parametrize("layout", [1, 2, 3])
def test_a_long_description_wraps_and_is_joined(layout: int) -> None:
    long = "Copper pipe, type L, half inch, ten foot length, bundle of twenty, cut to size on site"
    inv = edited(layout)
    first = inv.lines[0].model_copy(update={"description": long})
    got = parse_invoice(render(inv.model_copy(update={"lines": [first, *inv.lines[1:]]})))
    assert got.lines[0].description == long


def test_no_po_number_is_none() -> None:
    assert parse_invoice(render(scenario("dev-po_missing-01").email.invoice)).po_number is None


def pdf_with(lines: list[str], pages: int = 1) -> bytes:
    buf = io.BytesIO()
    c = Canvas(buf, invariant=1)
    for _ in range(pages):
        for n, text in enumerate(lines):
            c.drawString(50, 700 - 14 * n, text)
        c.showPage()
    c.save()
    return buf.getvalue()


@pytest.mark.parametrize(
    "pdf",
    [
        b"not a pdf",
        b"%PDF-1.4 truncated",
        pdf_with([]),
        pdf_with(["Dear customer, CNRY-SECRET-4410 is your code."]),
        pdf_with(["INVOICE", "Bill to: CNRY-SECRET-4410"]),
        pdf_with(["INVOICE"], pages=2),
    ],
    ids=["garbage", "truncated", "empty", "letter", "no_table", "two_pages"],
)
def test_an_unreadable_pdf_raises_without_quoting_it(pdf: bytes) -> None:
    with pytest.raises(InvoiceParseError) as error:
        parse_invoice(pdf)
    assert "CNRY" not in str(error.value)


def test_an_impossible_date_is_refused() -> None:
    with pytest.raises(InvoiceParseError, match="real date"):
        parse_invoice(render(edited(1, date="2026-02-30")))


@pytest.mark.parametrize("text", ["\u0661\u0662.\u0665\u0660", "12.\u00b250", "\uff11.00"])
def test_money_needs_ascii_digits(text: str) -> None:
    with pytest.raises(InvoiceParseError):
        money_cents(text)


@pytest.mark.parametrize("qty", ["\u00b2", "\u0663"])
def test_a_quantity_in_other_digits_is_a_parse_error(qty: str) -> None:
    from citeflow.checks.parse import _items, _Line

    row = _Line(((50.0, 55.0, "X"), (330.0, 335.0, qty), (380.0, 385.0, "1"), (460.0, 465.0, "1")))
    with pytest.raises(InvoiceParseError, match="whole number"):
        _items([row])


def test_a_long_layout_2_vendor_name_is_read_whole() -> None:
    name = "Northern Columbia River Plumbing Supply Company"  # starts left of x=200
    assert parse_invoice(render(edited(2, vendor_name=name))).vendor_name == name


def test_notes_that_quote_the_footer_are_kept() -> None:
    notes = "Please note: the SYNTHETIC TEST DATA label is printed below."
    assert parse_invoice(render(edited(1, notes=notes))).notes == notes
