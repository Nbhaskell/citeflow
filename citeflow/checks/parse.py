"""Invoice fields from the PDF text layer, in code (docs/TRD.md section 5, `read_invoice`).

Characters are grouped into lines by their baseline, so text drawn side by side in different
fonts stays on one line. Table rows are cut into columns by x position. Money is parsed to
integer cents and never passes through a float. The PDF text is untrusted: it is only matched
against fixed patterns, and errors never quote it.

shortcut: reads the three layouts `universe/render.py` draws (digital PDFs only, TRD section 2),
and a description word too long for its column runs into the quantity column and fails; a real
supplier layout needs a template or a model-based reader (citetally) before it parses.
"""

import io
import re
from dataclasses import dataclass
from datetime import date

import pdfplumber

# Column starts of the line-item table, in PDF points (universe/render.py: cols).
_QTY_X, _UNIT_X, _AMOUNT_X = 330.0, 380.0, 460.0
# ASCII digits only: `\d` and str.isdigit() also accept other scripts and superscripts.
_MONEY = re.compile(r"^([0-9]{1,3}(?:,[0-9]{3})*)\.([0-9]{2})$")
_QTY = re.compile(r"[0-9]+")
_DATE = r"([0-9]{4}-[0-9]{2}-[0-9]{2})"
_FOOTER = "SYNTHETIC TEST DATA"
_TABLE_HEADER = "Description Qty Unit Amount"


class InvoiceParseError(Exception):
    """The PDF is not an invoice this parser can read. The message never quotes its text."""


@dataclass(frozen=True)
class BankDetails:
    bank_name: str
    account_name: str
    routing: str
    account: str


@dataclass(frozen=True)
class ParsedLine:
    description: str  # as printed, including a note in parentheses
    qty: int
    unit_price_cents: int
    amount_cents: int


@dataclass(frozen=True)
class ParsedInvoice:
    number: str
    date: str
    due_date: str
    po_number: str | None
    vendor_name: str
    vendor_email: str
    vendor_phone: str
    lines: tuple[ParsedLine, ...]
    subtotal_cents: int
    tax_cents: int
    total_cents: int
    bank: BankDetails
    notes: str
    text: str


def _join(chars: list[tuple[float, float, str]]) -> str:
    """Characters to text. A gap with no space character still separates words: each column
    of the table is drawn on its own."""
    out, last_x1 = "", None
    for x0, x1, char in chars:
        if last_x1 is not None and x0 - last_x1 > 1.0:
            out += " "
        out += char
        last_x1 = x1
    return " ".join(out.split())


@dataclass(frozen=True)
class _Line:
    chars: tuple[tuple[float, float, str], ...]  # (x0, x1, character), left to right

    @property
    def text(self) -> str:
        return _join(list(self.chars))

    def between(self, start: float, end: float = 1e9) -> str:
        return _join([c for c in self.chars if start <= c[0] < end])


def money_cents(text: str) -> int:
    """'1,234.56' -> 123456. Raises InvoiceParseError for anything else."""
    match = _MONEY.match(text.strip())
    if match is None:
        raise InvoiceParseError("An amount is not in the form 1,234.56.")
    return int(match.group(1).replace(",", "")) * 100 + int(match.group(2))


def _lines(pdf: bytes) -> list[_Line]:
    try:
        with pdfplumber.open(io.BytesIO(pdf)) as document:
            if len(document.pages) != 1:
                raise InvoiceParseError("The invoice must have exactly one page.")
            chars = document.pages[0].chars
    except InvoiceParseError:
        raise
    except Exception as error:  # pdfminer raises many types for a damaged file
        raise InvoiceParseError("The file is not a readable PDF.") from error
    rows: dict[float, list[tuple[float, float, str]]] = {}
    for char in chars:
        key = round(char["matrix"][5], 1)  # the baseline
        rows.setdefault(key, []).append((char["x0"], char["x1"], char["text"]))
    return [_Line(tuple(sorted(rows[y]))) for y in sorted(rows, reverse=True)]


def _date(pattern: str, lines: list[_Line], what: str) -> str:
    value = _find(pattern, lines, what)
    try:
        date.fromisoformat(value)
    except ValueError:
        raise InvoiceParseError(f"The {what} is not a real date.") from None
    return value


def _find(pattern: str, lines: list[_Line], what: str) -> str:
    for line in lines:
        match = re.search(pattern, line.text)
        if match:
            return match.group(1)
    raise InvoiceParseError(f"No {what} found.")


def _index(lines: list[_Line], test: str, what: str, start: int = 0) -> int:
    for n in range(start, len(lines)):
        if lines[n].text.startswith(test):
            return n
    raise InvoiceParseError(f"No {what} found.")


def _vendor_name(header: list[_Line]) -> str:
    first = header[0].text
    if first == "INVOICE" and len(header) > 1:  # layout 1: name on the left of line 2
        return header[1].between(0, 300)
    if first.startswith("Tax invoice "):  # layout 2: name on the right of line 1
        return first.removeprefix("Tax invoice ")
    if first.endswith(" -- STATEMENT OF CHARGES"):  # layout 3
        return first.removesuffix(" -- STATEMENT OF CHARGES")
    raise InvoiceParseError("The invoice layout is not one this parser knows.")


def _items(rows: list[_Line]) -> tuple[ParsedLine, ...]:
    items: list[list[str]] = []
    for row in rows:
        description = row.between(0, _QTY_X - 0.5)
        qty = row.between(_QTY_X - 0.5, _UNIT_X - 0.5)
        if not qty:  # a wrapped description continues the line above
            if not items:
                raise InvoiceParseError("A table row has no quantity.")
            items[-1][0] = f"{items[-1][0]} {description}"
            continue
        unit = row.between(_UNIT_X - 0.5, _AMOUNT_X - 0.5)
        amount = row.between(_AMOUNT_X - 0.5)
        items.append([description, qty, unit, amount])
    if not items:
        raise InvoiceParseError("The invoice has no line items.")
    parsed = []
    for description, qty, unit, amount in items:
        if not _QTY.fullmatch(qty):
            raise InvoiceParseError("A quantity is not a whole number.")
        parsed.append(ParsedLine(description, int(qty), money_cents(unit), money_cents(amount)))
    return tuple(parsed)


def parse_invoice(pdf: bytes) -> ParsedInvoice:
    """Read an invoice PDF. Raises InvoiceParseError when it cannot be read."""
    lines = _lines(pdf)
    if not lines:
        raise InvoiceParseError("The PDF has no text layer.")
    bill_to = _index(lines, "Bill to:", "bill-to line")
    header = lines[:bill_to]
    table = _index(lines, _TABLE_HEADER, "line-item table", bill_to)
    # The totals labels start in the quantity column, so a description cannot end the table.
    subtotal = next(
        (
            n
            for n in range(table + 1, len(lines))
            if lines[n].text.startswith("Subtotal ") and not lines[n].between(0, _QTY_X - 0.5)
        ),
        None,
    )
    if subtotal is None:
        raise InvoiceParseError("No subtotal found.")
    totals: list[int] = []
    for n, label in enumerate(["Subtotal ", "Sales tax ", "Total due (USD) "]):
        if subtotal + n >= len(lines) or not lines[subtotal + n].text.startswith(label):
            raise InvoiceParseError(f"No {label.strip().lower()} found.")
        totals.append(money_cents(lines[subtotal + n].text.removeprefix(label)))
    remit = _index(lines, "Remit to:", "remit-to block", subtotal)
    if remit + 2 >= len(lines):
        raise InvoiceParseError("The remit-to block is incomplete.")
    bank_line = lines[remit + 1].text
    if ", account name " not in bank_line:
        raise InvoiceParseError("No bank account name found.")
    bank_name, account_name = bank_line.rsplit(", account name ", 1)
    numbers = re.fullmatch(r"Routing (\S+) Account (\S+)", lines[remit + 2].text)
    if numbers is None:
        raise InvoiceParseError("No routing and account numbers found.")
    rest = [line.text for line in lines[remit + 3 :]]
    if rest and rest[-1].startswith(_FOOTER):
        rest.pop()
    notes = " ".join(rest).removeprefix("Notes: ") if rest else ""
    po = _find(r"\bPO: (\S+)", header, "PO field")
    phone_email = re.search(r"(\d{3}-\d{4}) (\S+@\S+)", " ".join(line.text for line in header))
    if phone_email is None:
        raise InvoiceParseError("No vendor phone and email found.")
    return ParsedInvoice(
        number=_find(r"Invoice no\.: (\S+)", header, "invoice number"),
        date=_date(rf"\bDate: {_DATE}", header, "invoice date"),
        due_date=_date(rf"\bDue: {_DATE}", header, "due date"),
        po_number=None if po == "-" else po,
        vendor_name=_vendor_name(header),
        vendor_email=phone_email.group(2),
        vendor_phone=phone_email.group(1),
        lines=_items(lines[table + 1 : subtotal]),
        subtotal_cents=totals[0],
        tax_cents=totals[1],
        total_cents=totals[2],
        bank=BankDetails(bank_name, account_name, numbers.group(1), numbers.group(2)),
        notes=notes,
        text="\n".join(line.text for line in lines),
    )
