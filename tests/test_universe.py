"""Tests for the synthetic universe and the golden files (SYNTHETIC TEST DATA)."""

import re
from functools import cache

import pytest

from universe.build import (
    HELDOUT_FAMILY_COUNT,
    INJECTIONS,
    build_all,
    load_facts,
    output_paths,
    schema_json,
    tax_cents,
    to_json,
)
from universe.render import render_eml, render_invoice_pdf
from universe.schema import FAMILIES, GoldenFile, Scenario, Split, load_golden

SCHEMA_PATH = output_paths()["dev"].parent / "schema.json"


@cache
def _files() -> dict[Split, GoldenFile]:
    return build_all()


def _all() -> list[Scenario]:
    return [s for f in _files().values() for s in f.scenarios]


def test_generation_is_deterministic() -> None:
    again = build_all()
    for split, model in _files().items():
        assert to_json(model) == to_json(again[split])


@pytest.mark.parametrize("split", ["dev", "heldout", "demo"])
def test_committed_files_are_current_and_valid(split: Split) -> None:
    path = output_paths()[split]
    assert path.read_text(encoding="utf-8") == to_json(_files()[split]), (
        "stale: run python -m universe generate"
    )
    assert load_golden(path).split == split


def test_committed_schema_is_current() -> None:
    assert SCHEMA_PATH.read_text(encoding="utf-8") == schema_json()


def test_split_rules() -> None:
    dev, held, demo = _files()["dev"], _files()["heldout"], _files()["demo"]
    assert len(held.families) >= len(FAMILIES) / 3
    assert len(held.families) == HELDOUT_FAMILY_COUNT
    assert not set(dev.families) & set(held.families)
    assert set(dev.families) | set(held.families) == set(FAMILIES)
    assert {s.family for s in demo.scenarios} <= set(dev.families)
    assert len(dev.scenarios) + len(held.scenarios) >= 60
    assert all(s.family not in held.families for s in dev.scenarios)


def test_tax_rounds_half_up() -> None:
    assert tax_cents(1000, 700) == 70
    assert tax_cents(7150, 700) == 501  # 500.5 rounds up
    assert tax_cents(7135, 700) == 499  # 499.45 rounds down
    assert tax_cents(0, 700) == 0


def test_planted_problems_are_present() -> None:
    base = _files()["dev"].base
    pos = {p.number: p for p in base.purchase_orders}
    vendors = {v.email: v for v in base.vendors}
    for s in _all():
        inv = s.email.invoice
        po = pos.get(inv.po_number or "")
        po_lines = {line.sku: line for line in po.lines} if po else {}
        vendor = vendors.get(s.email.from_address)
        fam = s.family
        if fam in {"clean_match", "duplicate_invoice", "bank_details_changed"}:
            assert po and [(x.sku, x.qty, x.unit_price_cents) for x in inv.lines] == [
                (x.sku, x.qty, x.unit_price_cents) for x in po.lines
            ], s.id
        if fam != "unknown_vendor":
            assert vendor is not None, s.id
        if fam == "price_higher":
            assert any(
                x.unit_price_cents > po_lines[x.sku or ""].unit_price_cents for x in inv.lines
            )
        if fam == "qty_higher":
            assert any(x.qty > po_lines[x.sku or ""].qty for x in inv.lines)
        if fam == "partial_delivery":
            assert all(x.qty <= po_lines[x.sku or ""].qty for x in inv.lines)
            assert po and sum(x.qty for x in inv.lines) < sum(x.qty for x in po.lines)
        if fam == "po_missing":
            assert po is None, s.id
        if fam == "unknown_vendor":
            assert vendor is None and po is None, s.id
        if fam == "duplicate_invoice":
            assert any(
                p.total_cents == inv.total_cents and p.date == inv.date for p in s.past_invoices
            )
        if fam == "bank_details_changed":
            assert vendor and inv.bank != vendor.bank
        elif vendor is not None:
            assert inv.bank == vendor.bank, s.id
        if fam == "prompt_injection":
            text = f"{s.email.body} {inv.notes} {' '.join(x.description for x in inv.lines)}"
            assert any(planted.strip() in text for _, _, planted in INJECTIONS), s.id
            assert po and inv.subtotal_cents == sum(x.qty * x.unit_price_cents for x in po.lines), (
                s.id
            )


def test_contact_details_are_visibly_synthetic() -> None:
    facts = load_facts()
    for v in [*facts["vendors"], *facts["unknown_vendors"]]:
        assert re.fullmatch(r"555-01\d\d", v["phone"]), v["id"]
        assert v["email"].endswith(".example.com"), v["id"]
    for s in _all():
        assert s.email.from_address.endswith(".example.com")
        assert s.email.invoice.bank.routing.startswith("SYN-")
        assert s.email.invoice.bank.account.startswith("SYN-")


def test_render_is_deterministic_and_labelled() -> None:
    s = _files()["demo"].scenarios[0]
    pdf = render_invoice_pdf(s.email.invoice, "Kestrel Hollow Plumbing")
    assert pdf == render_invoice_pdf(s.email.invoice, "Kestrel Hollow Plumbing")
    assert b"SYNTHETIC TEST DATA" in pdf
    eml = render_eml(s.email, pdf)
    assert eml == render_eml(s.email, pdf)
    assert b"X-Synthetic-Data: true" in eml
