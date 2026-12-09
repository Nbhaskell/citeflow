"""check_invoice: pass, fail and edge cases for every code, and the dev golden set."""

from dataclasses import replace
from datetime import date

import pytest

from citeflow.checks.findings import Finding
from citeflow.checks.invoice import DUPLICATE_WINDOW_DAYS, EarlierInvoice, check_invoice
from citeflow.checks.parse import BankDetails, ParsedLine
from citeflow.models import CheckCode as C
from tests.check_support import DEV, parsed
from tests.test_compare import EXACT
from universe.schema import Scenario

BANK = BankDetails("Bank", "Vendor", "SYN-RT-1", "SYN-AC-1")
ISSUED = date(2026, 11, 1)  # EXACT.date
RECEIVED = date(2026, 11, 2)


def run(invoice=EXACT, *, bank=BANK, earlier=(), received=RECEIVED) -> list[Finding]:  # type: ignore[no-untyped-def]
    return check_invoice(invoice, bank_on_file=bank, earlier=list(earlier), received_on=received)


def test_a_correct_invoice_has_no_findings() -> None:
    assert run() == []


# DUPLICATE_SUSPECT


def test_the_same_invoice_number_is_a_duplicate_whatever_the_amount_and_date() -> None:
    old = EarlierInvoice(" inv-1 ", date(2025, 1, 1), 1)
    assert run(earlier=[old]) == [Finding(C.DUPLICATE_SUSPECT, found=" inv-1 ")]


@pytest.mark.parametrize("days", [0, 1, DUPLICATE_WINDOW_DAYS, -DUPLICATE_WINDOW_DAYS])
def test_same_amount_within_the_window_is_a_duplicate(days: int) -> None:
    old = EarlierInvoice("INV-0", date.fromordinal(ISSUED.toordinal() + days), EXACT.total_cents)
    assert [f.code for f in run(earlier=[old])] == [C.DUPLICATE_SUSPECT]


@pytest.mark.parametrize(
    ("days", "cents"),
    [(DUPLICATE_WINDOW_DAYS + 1, 0), (30, 0), (0, 1), (0, -1)],
    ids=["outside_window", "monthly_repeat", "one_cent_more", "one_cent_less"],
)
def test_other_amounts_or_dates_are_not_duplicates(days: int, cents: int) -> None:
    when = date.fromordinal(ISSUED.toordinal() - days)
    old = EarlierInvoice("INV-0", when, EXACT.total_cents + cents)
    assert run(earlier=[old]) == []


# BANK_DETAILS_CHANGED


@pytest.mark.parametrize("field", ["routing", "account"])
def test_a_changed_routing_or_account_number_is_found(field: str) -> None:
    changed = replace(EXACT, bank=replace(BANK, **{field: "SYN-XX-9"}))
    assert run(changed) == [Finding(C.BANK_DETAILS_CHANGED)]


def test_a_different_bank_or_account_name_alone_is_not_a_change() -> None:
    renamed = replace(EXACT, bank=replace(BANK, bank_name="Bank (new logo)", account_name="V"))
    assert run(renamed) == []


def test_no_bank_check_for_a_vendor_not_on_file() -> None:
    changed = replace(EXACT, bank=replace(BANK, account="SYN-XX-9"))
    assert run(changed, bank=None) == []


# MATH_ERROR


def test_a_wrong_line_amount_is_found_on_its_line() -> None:
    line = EXACT.lines[1]
    bad = replace(line, amount_cents=line.amount_cents + 1)
    inv = replace(EXACT, lines=(EXACT.lines[0], bad))
    found = run(inv)
    assert found[0] == Finding(C.MATH_ERROR, line=2, found=8001, expected=8000)
    assert [f.code for f in found] == [C.MATH_ERROR, C.MATH_ERROR]  # the subtotal no longer adds up


def test_a_wrong_subtotal_and_a_wrong_total_are_found() -> None:
    assert run(replace(EXACT, subtotal_cents=EXACT.subtotal_cents - 1)) == [
        Finding(C.MATH_ERROR, found=EXACT.subtotal_cents - 1, expected=EXACT.subtotal_cents),
        Finding(C.MATH_ERROR, found=EXACT.total_cents, expected=EXACT.subtotal_cents - 1),
    ]
    assert run(replace(EXACT, total_cents=EXACT.total_cents + 1)) == [
        Finding(C.MATH_ERROR, found=EXACT.total_cents + 1, expected=EXACT.total_cents)
    ]


def test_a_zero_quantity_line_adds_up() -> None:
    inv = replace(EXACT, lines=(*EXACT.lines, ParsedLine("Backordered item", 0, 999, 0)))
    assert run(inv) == []


# DUE_DATE_PAST


def test_due_on_the_day_it_arrives_is_not_past() -> None:
    assert run(replace(EXACT, due_date="2026-11-02")) == []


def test_due_before_it_arrives_is_past() -> None:
    assert run(replace(EXACT, due_date="2026-11-01")) == [
        Finding(C.DUE_DATE_PAST, found="2026-11-01")
    ]


# Dev golden set

PLANTED = {"DUPLICATE_SUSPECT", "BANK_DETAILS_CHANGED", "MATH_ERROR", "DUE_DATE_PAST"}


@pytest.mark.parametrize("s", DEV.scenarios, ids=lambda s: s.id)
def test_dev_golden_invoices_check_as_expected(s: Scenario) -> None:
    inv = parsed(s.id)
    vendor = next((v for v in DEV.base.vendors if v.email == inv.vendor_email), None)
    earlier = [
        EarlierInvoice(p.number, date.fromisoformat(p.date), p.total_cents) for p in s.past_invoices
    ]
    found = {
        f.code.value
        for f in check_invoice(
            inv,
            bank_on_file=None if vendor is None else BankDetails(**vendor.bank.model_dump()),
            earlier=earlier,
            received_on=date.fromisoformat(s.email.received_at[:10]),
        )
    }
    # Exactly the planted check codes: no false alarm on any other dev invoice.
    assert found == set(s.expected.codes_include) & PLANTED


def test_a_queued_entry_with_the_same_amount_is_a_duplicate_on_any_date() -> None:
    queued = EarlierInvoice("INV-0", None, EXACT.total_cents)
    assert run(earlier=[queued]) == [Finding(C.DUPLICATE_SUSPECT, found="INV-0")]
    other = EarlierInvoice("INV-0", None, EXACT.total_cents + 1)
    assert run(earlier=[other]) == []
