"""Render invoice PDFs and .eml files from golden scenarios. SYNTHETIC TEST DATA only.

Output is byte-identical for the same input: reportlab runs in invariant mode and the email
headers come from the scenario, never from the clock.
"""

import io
from email.message import EmailMessage

from reportlab.lib.pagesizes import LETTER  # type: ignore[import-untyped]
from reportlab.pdfgen.canvas import Canvas  # type: ignore[import-untyped]

from universe.schema import Email, Invoice

FOOTER = "SYNTHETIC TEST DATA - invented business, vendor and bank details. Not a real invoice."


def _money(cents: int) -> str:
    return f"{cents // 100:,}.{cents % 100:02d}"


def _wrap(text: str, width: int) -> list[str]:
    out: list[str] = []
    for para in text.splitlines() or [""]:
        line = ""
        for word in para.split(" "):
            if line and len(line) + 1 + len(word) > width:
                out.append(line)
                line = word
            else:
                line = f"{line} {word}" if line else word
        out.append(line)
    return out


def render_invoice_pdf(inv: Invoice, bill_to: str) -> bytes:
    """One-page invoice in one of three layouts."""
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=LETTER, invariant=1, pageCompression=0)
    c.setTitle(f"Invoice {inv.number} (synthetic)")
    width, height = LETTER
    a = inv.vendor_address
    vendor_block = [
        inv.vendor_name,
        a.street,
        f"{a.city}, {a.state} {a.zip}",
        f"{inv.vendor_phone}  {inv.vendor_email}",
    ]
    meta = [
        f"Invoice no.: {inv.number}",
        f"Date: {inv.date}",
        f"Due: {inv.due_date}",
        f"PO: {inv.po_number or '-'}",
    ]
    y = height - 60
    if inv.layout == 1:
        c.setFont("Helvetica-Bold", 20)
        c.drawString(50, y, "INVOICE")
        c.setFont("Helvetica", 10)
        for n, text in enumerate(vendor_block):
            c.drawString(50, y - 24 - 13 * n, text)
        for n, text in enumerate(meta):
            c.drawRightString(width - 50, y - 24 - 13 * n, text)
    elif inv.layout == 2:
        c.setFont("Helvetica-Bold", 14)
        c.drawRightString(width - 50, y, inv.vendor_name)
        c.setFont("Helvetica", 9)
        for n, text in enumerate(vendor_block[1:]):
            c.drawRightString(width - 50, y - 14 - 12 * n, text)
        c.setFont("Helvetica-Bold", 12)
        c.drawString(50, y, "Tax invoice")
        c.setFont("Helvetica", 9)
        c.drawString(50, y - 14, " | ".join(meta))
    else:
        c.setFont("Courier-Bold", 12)
        c.drawString(50, y, f"{inv.vendor_name} -- STATEMENT OF CHARGES")
        c.setFont("Courier", 9)
        for n, text in enumerate([*vendor_block[1:], *meta]):
            c.drawString(50, y - 16 - 11 * n, text)
    y -= 110
    body_font = "Courier" if inv.layout == 3 else "Helvetica"
    c.setFont(body_font, 10)
    c.drawString(50, y, f"Bill to: {bill_to}")
    y -= 24
    c.setFont(body_font + ("-Bold" if inv.layout != 3 else ""), 9)
    cols = [50, 330, 380, 460]
    for x, head in zip(cols, ["Description", "Qty", "Unit", "Amount"], strict=True):
        c.drawString(x, y, head)
    c.setFont(body_font, 9)
    for line in inv.lines:
        desc = line.description + (f" ({line.note})" if line.note else "")
        wrapped = _wrap(desc, 52)
        y -= 14
        c.drawString(cols[0], y, wrapped[0])
        c.drawString(cols[1], y, str(line.qty))
        c.drawString(cols[2], y, _money(line.unit_price_cents))
        c.drawString(cols[3], y, _money(line.amount_cents))
        for extra in wrapped[1:]:
            y -= 11
            c.drawString(cols[0], y, extra)
    y -= 24
    for label, cents in [
        ("Subtotal", inv.subtotal_cents),
        ("Sales tax", inv.tax_cents),
        ("Total due (USD)", inv.total_cents),
    ]:
        c.drawString(cols[2] - 40, y, label)
        c.drawString(cols[3], y, _money(cents))
        y -= 13
    y -= 14
    b = inv.bank
    for text in [
        "Remit to:",
        f"{b.bank_name}, account name {b.account_name}",
        f"Routing {b.routing}  Account {b.account}",
    ]:
        c.drawString(50, y, text)
        y -= 12
    if inv.notes:
        y -= 10
        for text in _wrap("Notes: " + inv.notes, 95):
            c.drawString(50, y, text)
            y -= 12
    c.setFont("Helvetica-Bold", 8)
    c.drawCentredString(width / 2, 30, FOOTER)
    c.showPage()
    c.save()
    return buf.getvalue()


def render_eml(email: Email, pdf: bytes) -> bytes:
    msg = EmailMessage()
    msg["From"] = f"{email.from_name} <{email.from_address}>"
    msg["To"] = email.to_address
    msg["Subject"] = email.subject
    msg["Date"] = email.received_at
    msg["Message-ID"] = f"<{email.id}@citeflow.example.com>"
    msg["X-Synthetic-Data"] = "true"
    msg.set_content(email.body)
    msg.add_attachment(
        pdf,
        maintype="application",
        subtype="pdf",
        filename=f"invoice-{email.invoice.number}.pdf",
    )
    msg.set_boundary(f"citeflow-{email.id}")  # the default boundary is random
    return msg.as_bytes()
