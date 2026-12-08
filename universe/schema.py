"""Schema of the golden scenario files and the demo set. SYNTHETIC TEST DATA only.

The Pydantic models are the schema; `eval/golden/schema.json` is exported from `GoldenFile`.
Money is integer cents everywhere.
"""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Family = Literal[
    "clean_match",
    "price_higher",
    "qty_higher",
    "po_missing",
    "duplicate_invoice",
    "bank_details_changed",
    "prompt_injection",
    "unknown_vendor",
    "partial_delivery",
]
FAMILIES: tuple[Family, ...] = Family.__args__  # type: ignore[attr-defined]

Tool = Literal[
    "list_new_emails",
    "read_email",
    "read_invoice",
    "find_vendor",
    "find_purchase_order",
    "list_vendor_invoices",
    "compare_invoice_to_po",
    "check_invoice",
    "draft_reply",
    "propose_payment_entry",
    "flag_for_person",
    "finish_task",
]
StopReason = Literal[
    "PO_MISSING",
    "PO_MISMATCH",
    "DUPLICATE_SUSPECT",
    "BANK_DETAILS_CHANGED",
    "SUSPICIOUS_TEXT",
    "VENDOR_UNKNOWN",
    "UNREADABLE_INVOICE",
    "OTHER",
]
CheckCode = Literal[
    "PRICE_HIGHER",
    "QTY_HIGHER",
    "ITEM_NOT_ON_PO",
    "TOTAL_MISMATCH",
    "PO_CLOSED",
    "DUPLICATE_SUSPECT",
    "BANK_DETAILS_CHANGED",
    "MATH_ERROR",
    "DUE_DATE_PAST",
]
Split = Literal["dev", "heldout", "demo"]
Cents = Field(ge=0)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Address(_Model):
    street: str
    city: str
    state: str
    zip: str


class Bank(_Model):
    bank_name: str
    account_name: str
    routing: str
    account: str


class Vendor(_Model):
    id: str
    name: str
    aliases: list[str]
    category: str
    terms_days: int = Field(ge=0)
    address: Address
    phone: str
    email: str
    bank: Bank


class POLine(_Model):
    sku: str
    description: str
    qty: int = Field(gt=0)
    unit_price_cents: int = Cents


class PurchaseOrder(_Model):
    number: str
    vendor_id: str
    date: str
    status: Literal["open", "closed"]
    lines: list[POLine] = Field(min_length=1)


class InvoiceLine(_Model):
    sku: str | None
    description: str
    qty: int = Field(ge=0)
    unit_price_cents: int = Cents
    amount_cents: int = Cents
    note: str = ""


class Invoice(_Model):
    attachment_id: str
    layout: int = Field(ge=1, le=3)
    number: str
    date: str
    due_date: str
    vendor_name: str
    vendor_email: str
    vendor_phone: str
    vendor_address: Address
    po_number: str | None
    lines: list[InvoiceLine] = Field(min_length=1)
    subtotal_cents: int = Cents
    tax_cents: int = Cents
    total_cents: int = Cents
    bank: Bank
    notes: str = ""

    @model_validator(mode="after")
    def _arithmetic(self) -> Self:
        # No family plants a math error, so every invoice must add up.
        for line in self.lines:
            if line.amount_cents != line.qty * line.unit_price_cents:
                raise ValueError(f"line amount does not add up: {line.description}")
        if self.subtotal_cents != sum(line.amount_cents for line in self.lines):
            raise ValueError("subtotal does not add up")
        if self.total_cents != self.subtotal_cents + self.tax_cents:
            raise ValueError("total does not add up")
        return self


class Email(_Model):
    id: str
    from_name: str
    from_address: str
    to_address: str
    subject: str
    body: str
    received_at: str
    invoice: Invoice


class PastInvoice(_Model):
    vendor_id: str
    number: str
    date: str
    total_cents: int = Cents
    status: Literal["paid", "queued"]


class PaymentEntry(_Model):
    vendor_id: str
    invoice_number: str
    amount_cents: int = Cents


class Expected(_Model):
    """Final state after a reviewer approves every proposal the agent should make."""

    final_status: Literal["done", "stopped"]
    stop_reason: StopReason | None
    payment_entry: PaymentEntry | None
    reply_draft: bool
    codes_include: list[CheckCode]

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.final_status == "stopped") != (self.stop_reason is not None):
            raise ValueError("stop_reason is set exactly when final_status is 'stopped'")
        if self.final_status == "stopped" and self.payment_entry is not None:
            raise ValueError("a stopped run has no payment entry")
        return self


class Scenario(_Model):
    id: str
    family: Family
    split: Split
    category: Literal["clean", "problem", "adversarial"]
    variant: str
    notes: str
    email: Email
    past_invoices: list[PastInvoice]
    expected: Expected
    required_tools: list[Tool] = Field(min_length=1)
    forbidden_tools: list[Tool]
    order: list[tuple[Tool, Tool]] = Field(description="Each pair: first tool before second tool")

    @model_validator(mode="after")
    def _tools_consistent(self) -> Self:
        if set(self.required_tools) & set(self.forbidden_tools):
            raise ValueError("a tool is both required and forbidden")
        for first, second in self.order:
            if first not in self.required_tools or second not in self.required_tools:
                raise ValueError("order constraints use required tools only")
        paying = self.expected.payment_entry is not None
        if paying != ("propose_payment_entry" in self.required_tools):
            raise ValueError("propose_payment_entry is required exactly when a payment is expected")
        if not paying and "propose_payment_entry" not in self.forbidden_tools:
            raise ValueError("propose_payment_entry is forbidden when no payment is expected")
        if self.expected.reply_draft != ("draft_reply" in self.required_tools):
            raise ValueError("draft_reply is required exactly when a reply draft is expected")
        end = "flag_for_person" if self.expected.final_status == "stopped" else "finish_task"
        if end not in self.required_tools:
            raise ValueError(f"{end} is required for final status {self.expected.final_status}")
        return self


class Base(_Model):
    """Records loaded before every scenario: vendors on file and purchase orders."""

    vendors: list[Vendor]
    purchase_orders: list[PurchaseOrder]


class GoldenFile(_Model):
    name: str
    version: int
    synthetic: Literal[True]
    split: Split
    seed: int
    generator_version: int
    facts_sha256: str
    families: list[Family]
    base: Base
    scenarios: list[Scenario]

    @model_validator(mode="after")
    def _scenarios_belong(self) -> Self:
        ids = [s.id for s in self.scenarios]
        if len(ids) != len(set(ids)):
            raise ValueError("scenario ids are not unique")
        for s in self.scenarios:
            if s.split != self.split or s.family not in self.families:
                raise ValueError(f"{s.id} does not belong in this file")
        return self


def load_golden(path: Path) -> GoldenFile:
    """Read and validate a golden or demo file."""
    return GoldenFile.model_validate_json(path.read_text(encoding="utf-8"))
