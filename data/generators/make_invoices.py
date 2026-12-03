"""Render the twelve demo invoices with four visually different templates (reportlab).

Text PDFs go straight to data/invoices/. Scenarios marked `scan=True` are rendered to data/generators/_build/
and turned into image-only PDFs by make_scans.py. Output is deterministic (reportlab invariant mode).
Run: python data/generators/make_invoices.py
"""
from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

sys.path.insert(0, str(Path(__file__).resolve().parent))

from invoice_specs import BUYER, SPECS, InvoiceSpec, fmt_date, inr_plain, qty_str, words_indian  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "invoices"
BUILD = ROOT / "data" / "generators" / "_build"
W, H = A4
M = 40  # margin

LOGO = {
    "V001": ("SG", colors.HexColor("#8c2f2b")),
    "V002": ("N", colors.HexColor("#1f6f78")),
    "V003": ("K", colors.HexColor("#2d4a7a")),
    "V004": ("APEX", colors.HexColor("#c45d12")),
    "V005": ("ORION", colors.HexColor("#3c3c8c")),
    "V006": ("MPH", colors.HexColor("#555555")),
    "V007": ("AH", colors.HexColor("#2f6b3a")),
}


def wrap(c: canvas.Canvas, text: str, x: float, y: float, width: float, font: str, size: float,
         leading: float | None = None, color=colors.black) -> float:
    """Draw wrapped text; return the y below the last line."""
    leading = leading or size * 1.25
    c.setFont(font, size)
    c.setFillColor(color)
    for line in simpleSplit(text, font, size, width):
        c.drawString(x, y, line)
        y -= leading
    return y


def right(c: canvas.Canvas, text: str, x: float, y: float, font: str, size: float, color=colors.black):
    c.setFont(font, size)
    c.setFillColor(color)
    c.drawRightString(x, y, text)


def tax_rows(spec: InvoiceSpec) -> list[tuple[str, str]]:
    rate = spec.lines[0].gst_rate
    if spec.tax_mode == "igst":
        return [(f"IGST @ {rate:.0f}%", inr_plain(spec.igst))]
    half = rate / 2
    return [(f"CGST @ {half:g}%", inr_plain(spec.cgst)), (f"SGST @ {half:g}%", inr_plain(spec.sgst))]


# =========================================================================================== Template A
def template_a(c: canvas.Canvas, spec: InvoiceSpec):
    """Classic boxed GST invoice: logo block, full grid table, Helvetica."""
    v = spec.vendor
    ink = colors.HexColor("#222222")
    initials, col = LOGO[spec.vendor_id]
    top = H - M
    c.setFillColor(col)
    c.roundRect(M, top - 46, 46, 46, 6, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 17)
    c.drawCentredString(M + 23, top - 29, initials)
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 15)
    c.drawString(M + 58, top - 14, v["legal_name"])
    y = wrap(c, v["address"], M + 58, top - 27, 280, "Helvetica", 8)
    wrap(c, f"GSTIN: {v['gstin']}   |   {spec.email}   |   {v['contact_phone']}", M + 58, y, 320, "Helvetica", 8)
    right(c, spec.doc_title, W - M, top - 16, "Helvetica-Bold", 16, col)
    right(c, "Original for Recipient", W - M, top - 29, "Helvetica", 8, colors.grey)

    # meta grid
    y0 = top - 70
    c.setStrokeColor(colors.HexColor("#999999"))
    c.setLineWidth(0.6)
    cells = [("Invoice No.", spec.invoice_number or ""), ("Invoice Date", fmt_date(spec.invoice_date, "A")),
             ("Buyer's Order No.", spec.po_reference or "—"), ("Due Date", fmt_date(spec.due_date, "A"))]
    cw = (W - 2 * M) / 4
    c.rect(M, y0 - 34, W - 2 * M, 34)
    for i, (k, val) in enumerate(cells):
        x = M + i * cw
        if i:
            c.line(x, y0 - 34, x, y0)
        c.setFont("Helvetica", 7.5)
        c.setFillColor(colors.HexColor("#666666"))
        c.drawString(x + 6, y0 - 12, k)
        c.setFont("Helvetica-Bold", 10)
        c.setFillColor(ink)
        c.drawString(x + 6, y0 - 26, val)

    # bill to / ship to
    y1 = y0 - 34
    c.rect(M, y1 - 70, W - 2 * M, 70)
    c.line(W / 2, y1 - 70, W / 2, y1)
    for x, head, lines in (
        (M + 6, "Bill To", [BUYER["legal_name"], BUYER["address"], f"GSTIN: {BUYER['gstin']}",
                            "State: Haryana (06)"]),
        (W / 2 + 6, "Ship To", [spec.extra.get("ship_to", BUYER["legal_name"]), BUYER["address"]]),
    ):
        c.setFont("Helvetica-Bold", 8)
        c.setFillColor(col)
        c.drawString(x, y1 - 12, head.upper())
        yy = y1 - 24
        for j, ln in enumerate(lines):
            yy = wrap(c, ln, x, yy, W / 2 - M - 14, "Helvetica-Bold" if j == 0 else "Helvetica", 8.5, 10.5, ink)

    # line table with full grid
    cols = [("#", 22), ("Description of Goods", 205), ("HSN", 46), ("Qty", 46), ("Unit", 40), ("Rate", 70),
            ("Amount", 0)]
    widths = [w for _, w in cols]
    widths[-1] = (W - 2 * M) - sum(widths[:-1])
    y2 = y1 - 82
    c.setFillColor(colors.HexColor("#f1ece6"))
    c.rect(M, y2 - 18, W - 2 * M, 18, stroke=1, fill=1)
    x = M
    c.setFillColor(ink)
    c.setFont("Helvetica-Bold", 8)
    for (name, _), w in zip(cols, widths):
        if name in ("Qty", "Rate", "Amount"):
            c.drawRightString(x + w - 5, y2 - 12, name)
        else:
            c.drawString(x + 5, y2 - 12, name)
        x += w
    y = y2 - 18
    for i, ln in enumerate(spec.lines, start=1):
        desc_lines = simpleSplit(ln.description, "Helvetica", 8.5, widths[1] - 10)
        hgt = max(20, 8 + 11 * len(desc_lines))
        c.rect(M, y - hgt, W - 2 * M, hgt)
        vals = [str(i), None, ln.hsn_sac, qty_str(ln.qty), ln.unit, inr_plain(ln.unit_price), inr_plain(ln.amount)]
        x = M
        for k, (val, w) in enumerate(zip(vals, widths)):
            if k:
                c.line(x, y - hgt, x, y)
            if k == 1:
                yy = y - 12
                for dl in desc_lines:
                    c.setFont("Helvetica", 8.5)
                    c.drawString(x + 5, yy, dl)
                    yy -= 11
            elif k in (3, 5, 6):
                c.setFont("Helvetica", 8.5)
                c.drawRightString(x + w - 5, y - 13, val)
            else:
                c.setFont("Helvetica", 8.5)
                c.drawString(x + 5, y - 13, val)
            x += w
        y -= hgt

    # totals
    y_tot = y
    rows = [("Taxable Value", inr_plain(spec.subtotal))] + tax_rows(spec) + [("Invoice Total (INR)", inr_plain(spec.total))]
    tx = W - M - 220
    for k, (label, val) in enumerate(rows):
        last = k == len(rows) - 1
        hgt = 18
        if last:
            c.setFillColor(colors.HexColor("#f1ece6"))
            c.rect(tx, y - hgt, 220, hgt, stroke=1, fill=1)
        else:
            c.rect(tx, y - hgt, 220, hgt)
        c.setFillColor(ink)
        c.setFont("Helvetica-Bold" if last else "Helvetica", 9)
        c.drawString(tx + 6, y - 12.5, label)
        c.drawRightString(W - M - 6, y - 12.5, val)
        y -= hgt
    yw = wrap(c, f"Amount in words: {words_indian(spec.total)}", M, y_tot - 14, 245, "Helvetica-Oblique", 8.5)

    # bank + notes
    yb = min(y, yw) - 24
    bank = spec.bank_details
    c.setFont("Helvetica-Bold", 8.5)
    c.setFillColor(col)
    c.drawString(M, yb, "BANK DETAILS FOR NEFT / RTGS")
    c.setFillColor(ink)
    yy = yb - 13
    for line in (f"Account Name: {bank['account_name']}", f"Bank: {bank['bank_name']}",
                 f"A/c No.: {bank['account_no']}", f"IFSC: {bank['ifsc']}"):
        c.setFont("Helvetica", 8.5)
        c.drawString(M, yy, line)
        yy -= 11.5
    if spec.notes:
        yy = wrap(c, f"Note: {spec.notes}", M, yy - 6, 300, "Helvetica-Bold", 8.5, 11, colors.HexColor("#8c2f2b"))
    terms = ["Goods once sold will not be taken back.", "Interest @ 18% p.a. will be charged on overdue bills.",
             "Subject to Thane jurisdiction." if spec.vendor_id == "V001" else "Subject to local jurisdiction."]
    yy -= 10
    c.setFont("Helvetica-Bold", 8)
    c.drawString(M, yy, "Terms & Conditions")
    for t in terms:
        yy -= 10.5
        c.setFont("Helvetica", 7.5)
        c.drawString(M, yy, t)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawRightString(W - M, yb, f"For {v['legal_name']}")
    c.setFont("Helvetica", 8)
    c.drawRightString(W - M, yb - 52, "Authorised Signatory")
    c.setFont("Helvetica", 7)
    c.setFillColor(colors.grey)
    c.drawCentredString(W / 2, M - 12, "This is a computer generated invoice.")


# =========================================================================================== Template B
def template_b(c: canvas.Canvas, spec: InvoiceSpec):
    """Modern SaaS style: accent bar, key-value header, zebra rows, no vertical rules."""
    v = spec.vendor
    initials, col = LOGO[spec.vendor_id]
    ink = colors.HexColor("#1d2329")
    mute = colors.HexColor("#6b7680")
    c.setFillColor(col)
    c.rect(0, H - 10, W, 10, stroke=0, fill=1)
    c.setFont("Helvetica-Bold", 22)
    c.setFillColor(col)
    c.drawString(M, H - 58, initials if len(initials) > 2 else v["legal_name"].split()[0])
    c.setFont("Helvetica", 9)
    c.setFillColor(ink)
    c.drawString(M, H - 74, v["legal_name"])
    y = wrap(c, v["address"], M, H - 86, 250, "Helvetica", 8, 10, mute)
    c.setFont("Helvetica", 8)
    c.setFillColor(mute)
    c.drawString(M, y, f"GSTIN {v['gstin']}")
    c.drawString(M, y - 10, spec.email)

    title = "Invoice" if spec.doc_title == "TAX INVOICE" else spec.doc_title.title()
    right(c, title, W - M, H - 58, "Helvetica-Bold", 24, ink)
    if spec.doc_title == "TAX INVOICE":
        right(c, "Tax invoice under Section 31, CGST Act", W - M, H - 72, "Helvetica", 7.5, mute)
    kv = []
    if spec.invoice_number:
        kv.append(("Bill #", spec.invoice_number))
    if spec.invoice_date:
        kv.append(("Bill date", fmt_date(spec.invoice_date, "B")))
    if spec.due_date:
        kv.append(("Payment due", fmt_date(spec.due_date, "B")))
    if spec.po_reference:
        kv.append(("Purchase order", spec.po_reference))
    if spec.extra.get("period"):
        kv.append(("Service period", spec.extra["period"]))
    yy = H - 96
    for k, val in kv:
        right(c, k, W - M - 120, yy, "Helvetica", 8.5, mute)
        right(c, val, W - M, yy, "Helvetica-Bold", 8.5, ink)
        yy -= 13

    # billed to
    yb = min(yy, y - 20) - 14
    c.setFont("Helvetica-Bold", 7.5)
    c.setFillColor(mute)
    c.drawString(M, yb, "BILLED TO")
    c.setFont("Helvetica-Bold", 10)
    c.setFillColor(ink)
    c.drawString(M, yb - 14, BUYER["legal_name"])
    y2 = wrap(c, BUYER["address"], M, yb - 26, 260, "Helvetica", 8.5, 10.5, ink)
    c.setFont("Helvetica", 8.5)
    c.drawString(M, y2, f"GSTIN {BUYER['gstin']}  ·  Place of supply: Haryana (06)")

    # table
    y3 = y2 - 30
    cols = [("Description", 250), ("SAC/HSN", 60), ("Qty", 50), ("Rate (INR)", 75), ("Amount (INR)", 0)]
    widths = [w for _, w in cols]
    widths[-1] = (W - 2 * M) - sum(widths[:-1])
    c.setStrokeColor(ink)
    c.setLineWidth(1.2)
    c.line(M, y3, W - M, y3)
    x = M
    for (name, _), w in zip(cols, widths):
        if name.startswith(("Qty", "Rate", "Amount")):
            right(c, name, x + w - 4, y3 - 13, "Helvetica-Bold", 8, ink)
        else:
            c.setFont("Helvetica-Bold", 8)
            c.drawString(x + 4, y3 - 13, name)
        x += w
    c.setLineWidth(0.5)
    c.line(M, y3 - 19, W - M, y3 - 19)
    y = y3 - 19
    for i, ln in enumerate(spec.lines):
        desc_lines = simpleSplit(ln.description, "Helvetica", 9, widths[0] - 8)
        hgt = max(22, 10 + 11 * len(desc_lines))
        if i % 2 == 0:
            c.setFillColor(colors.HexColor("#f4f6f7"))
            c.rect(M, y - hgt, W - 2 * M, hgt, stroke=0, fill=1)
        c.setFillColor(ink)
        yy = y - 14
        for dl in desc_lines:
            c.setFont("Helvetica", 9)
            c.drawString(M + 4, yy, dl)
            yy -= 11
        x = M + widths[0]
        for val, w in zip([ln.hsn_sac, f"{qty_str(ln.qty)} {ln.unit}", inr_plain(ln.unit_price), inr_plain(ln.amount)],
                          widths[1:]):
            if val == ln.hsn_sac:
                c.setFont("Helvetica", 9)
                c.drawString(x + 4, y - 14, val)
            else:
                right(c, val, x + w - 4, y - 14, "Helvetica", 9, ink)
            x += w
        y -= hgt
    c.setStrokeColor(colors.HexColor("#c9cfd4"))
    c.line(M, y, W - M, y)

    rows = [("Subtotal", inr_plain(spec.subtotal))] + tax_rows(spec)
    tx = W - M - 200
    y -= 18
    for label, val in rows:
        right(c, label, tx + 100, y, "Helvetica", 9, mute)
        right(c, val, W - M - 4, y, "Helvetica", 9, ink)
        y -= 15
    y -= 8
    c.setFillColor(col)
    c.rect(tx, y - 10, 200, 24, stroke=0, fill=1)
    right(c, "Total due (INR)", tx + 100, y - 2, "Helvetica-Bold", 10, colors.white)
    right(c, inr_plain(spec.total), W - M - 4, y - 2, "Helvetica-Bold", 10, colors.white)
    y -= 30
    yw = wrap(c, words_indian(spec.total), M, y, W - 2 * M, "Helvetica-Oblique", 8.5, 11, mute)

    # payment
    yp = yw - 20
    bank = spec.bank_details
    c.setFont("Helvetica-Bold", 7.5)
    c.setFillColor(mute)
    c.drawString(M, yp, "PAYMENT DETAILS")
    rows = [("Account name", bank["account_name"]), ("Bank", bank["bank_name"]),
            ("Account number", bank["account_no"]), ("IFSC", bank["ifsc"])]
    yy = yp - 14
    for k, val in rows:
        c.setFont("Helvetica", 8.5)
        c.setFillColor(mute)
        c.drawString(M, yy, k)
        c.setFont("Helvetica-Bold", 8.5)
        c.setFillColor(ink)
        c.drawString(M + 90, yy, val)
        yy -= 12
    if spec.notes:
        box_h = 14 + 11 * len(simpleSplit(spec.notes, "Helvetica-Bold", 8.5, 230))
        c.setFillColor(colors.HexColor("#fff6dd"))
        c.setStrokeColor(colors.HexColor("#e0b84a"))
        c.rect(W - M - 250, yp - box_h + 8, 250, box_h, stroke=1, fill=1)
        wrap(c, spec.notes, W - M - 240, yp - 6, 230, "Helvetica-Bold", 8.5, 11, ink)
    c.setFont("Helvetica", 7.5)
    c.setFillColor(mute)
    c.drawString(M, M, f"Questions about this bill? Write to {spec.email}")
    c.drawRightString(W - M, M, "Thank you for your business.")


# =========================================================================================== Template C
def template_c(c: canvas.Canvas, spec: InvoiceSpec):
    """Transporter style: Courier, centred header, consignment block, ruled table."""
    v = spec.vendor
    ink = colors.HexColor("#111111")
    c.setFillColor(ink)
    c.setFont("Courier-Bold", 18)
    c.drawCentredString(W / 2, H - M - 8, v["legal_name"].upper())
    c.setFont("Courier", 8.5)
    c.drawCentredString(W / 2, H - M - 22, v["address"])
    c.drawCentredString(W / 2, H - M - 33, f"GSTIN {v['gstin']}  PAN {v['pan']}  Ph {v['contact_phone']}")
    c.drawCentredString(W / 2, H - M - 44, f"Email {spec.email}   Transport Agency (GTA) — SAC 9965")
    c.setLineWidth(1.5)
    c.line(M, H - M - 52, W - M, H - M - 52)
    c.setFont("Courier-Bold", 12)
    c.drawCentredString(W / 2, H - M - 68, spec.doc_title)
    c.setLineWidth(0.5)
    c.line(M, H - M - 74, W - M, H - M - 74)

    y = H - M - 92
    left = [("Tax Invoice No", spec.invoice_number or ""), ("Date", fmt_date(spec.invoice_date, "C")),
            ("Client PO", spec.po_reference or "N/A"), ("Due on", fmt_date(spec.due_date, "C"))]
    right_ = [("Vehicle No", spec.extra.get("vehicle", "")), ("LR / Consignment", spec.extra.get("lr", "")),
              ("Route", spec.extra.get("route", "")), ("Reverse charge", "No")]
    for i, ((k1, v1), (k2, v2)) in enumerate(zip(left, right_)):
        yy = y - i * 13
        c.setFont("Courier", 9)
        c.drawString(M, yy, f"{k1:<15}: ")
        c.setFont("Courier-Bold", 9)
        c.drawString(M + 102, yy, v1)
        c.setFont("Courier", 9)
        c.drawString(W / 2 + 10, yy, f"{k2:<17}: ")
        c.setFont("Courier-Bold", 9)
        c.drawString(W / 2 + 125, yy, v2)
    y -= 4 * 13 + 8
    c.line(M, y, W - M, y)
    y -= 14
    c.setFont("Courier-Bold", 9)
    c.drawString(M, y, "Consignee / Billed to:")
    c.setFont("Courier", 9)
    c.drawString(M + 140, y, BUYER["legal_name"])
    c.drawString(M + 140, y - 11, BUYER["address"])
    c.drawString(M + 140, y - 22, f"GSTIN {BUYER['gstin']} (Haryana)")
    y -= 38
    c.line(M, y, W - M, y)

    cols = [("SN", 26), ("PARTICULARS", 215), ("SAC", 50), ("QTY", 55), ("RATE", 75), ("AMOUNT", 0)]
    widths = [w for _, w in cols]
    widths[-1] = (W - 2 * M) - sum(widths[:-1])
    y -= 13
    x = M
    c.setFont("Courier-Bold", 9)
    for (name, _), w in zip(cols, widths):
        if name in ("QTY", "RATE", "AMOUNT"):
            c.drawRightString(x + w - 4, y, name)
        else:
            c.drawString(x + 2, y, name)
        x += w
    y -= 6
    c.setDash(2, 2)
    c.line(M, y, W - M, y)
    c.setDash()
    for i, ln in enumerate(spec.lines, start=1):
        desc = simpleSplit(ln.description, "Courier", 8.5, widths[1] - 6)
        y -= 13
        x = M
        c.setFont("Courier", 8.5)
        c.drawString(x + 2, y, f"{i:02d}")
        yy = y
        for dl in desc:
            c.drawString(M + widths[0] + 2, yy, dl)
            yy -= 10.5
        x = M + widths[0] + widths[1]
        c.drawString(x + 2, y, ln.hsn_sac)
        x += widths[2]
        c.drawRightString(x + widths[3] - 4, y, f"{qty_str(ln.qty)} {ln.unit}")
        x += widths[3]
        c.drawRightString(x + widths[4] - 4, y, inr_plain(ln.unit_price))
        x += widths[4]
        c.drawRightString(x + widths[5] - 4, y, inr_plain(ln.amount))
        y = yy - 4
    c.setDash(2, 2)
    c.line(M, y, W - M, y)
    c.setDash()
    rows = [("TAXABLE VALUE", inr_plain(spec.subtotal))] + [(k.upper(), val) for k, val in tax_rows(spec)]
    for label, val in rows:
        y -= 13
        c.setFont("Courier", 9)
        c.drawRightString(W - M - 110, y, label)
        c.drawRightString(W - M - 4, y, val)
    y -= 8
    c.setLineWidth(1.2)
    c.line(W - M - 260, y, W - M, y)
    y -= 14
    c.setFont("Courier-Bold", 10)
    c.drawRightString(W - M - 110, y, "GRAND TOTAL INR")
    c.drawRightString(W - M - 4, y, inr_plain(spec.total))
    y -= 6
    c.line(W - M - 260, y, W - M, y)
    c.setLineWidth(0.5)
    y -= 18
    y = wrap(c, words_indian(spec.total).upper(), M, y, W - 2 * M, "Courier", 8.5, 10.5, ink)
    y -= 14
    bank = spec.bank_details
    c.setFont("Courier-Bold", 9)
    c.drawString(M, y, "REMIT TO")
    c.setFont("Courier", 9)
    for line in (f"{bank['account_name']}", f"{bank['bank_name']}  A/C {bank['account_no']}", f"IFSC {bank['ifsc']}"):
        y -= 11
        c.drawString(M, y, line)
    y -= 20
    for t in ("1. Freight charged as per agreed contract rates. GST payable under forward charge.",
              "2. Claims for shortage/damage must be noted on the POD at delivery.",
              "3. Payment within 30 days of invoice date."):
        c.setFont("Courier", 7.5)
        c.drawString(M, y, t)
        y -= 10
    c.setFont("Courier-Bold", 9)
    c.drawRightString(W - M, y - 10, f"for {v['legal_name'].upper()}")
    c.setFont("Courier", 8)
    c.drawRightString(W - M, y - 50, "(Authorised Signatory)")


# =========================================================================================== Template D
def template_d(c: canvas.Canvas, spec: InvoiceSpec):
    """Small-business style: Times, centred letterhead, double rule, simple table."""
    v = spec.vendor
    ink = colors.HexColor("#1a1a1a")
    _, col = LOGO[spec.vendor_id]
    c.setFillColor(col)
    c.setFont("Times-Bold", 22)
    c.drawCentredString(W / 2, H - M - 10, v["legal_name"])
    c.setFillColor(ink)
    c.setFont("Times-Italic", 9.5)
    tag = "Stationery · Office Supplies · Printing Consumables" if spec.vendor_id == "V003" else "Labels · Cartons · Commercial Printing"
    c.drawCentredString(W / 2, H - M - 24, tag)
    c.setFont("Times-Roman", 9)
    c.drawCentredString(W / 2, H - M - 37, v["address"])
    c.drawCentredString(W / 2, H - M - 48, f"Phone: {v['contact_phone']}  ·  E-mail: {spec.email}")
    c.setFont("Times-Bold", 9.5)
    c.drawCentredString(W / 2, H - M - 60, f"GSTIN: {v['gstin']}")
    c.setStrokeColor(ink)
    c.setLineWidth(1.4)
    c.line(M, H - M - 68, W - M, H - M - 68)
    c.setLineWidth(0.5)
    c.line(M, H - M - 71, W - M, H - M - 71)
    c.setFont("Times-Bold", 13)
    c.drawCentredString(W / 2, H - M - 88, spec.doc_title.title())

    y = H - M - 110
    c.setFont("Times-Roman", 10.5)
    c.drawString(M, y, "Bill No.:")
    c.setFont("Times-Bold", 10.5)
    c.drawString(M + 48, y, spec.invoice_number or "")
    c.setFont("Times-Roman", 10.5)
    c.drawRightString(W - M - 70, y, "Dated:")
    c.setFont("Times-Bold", 10.5)
    c.drawRightString(W - M, y, fmt_date(spec.invoice_date, "D"))
    y -= 18
    c.setFont("Times-Roman", 10.5)
    c.drawString(M, y, "To,")
    c.setFont("Times-Bold", 10.5)
    c.drawString(M, y - 13, f"M/s {BUYER['legal_name']}")
    c.setFont("Times-Roman", 10)
    c.drawString(M, y - 26, BUYER["address"])
    c.drawString(M, y - 39, f"GSTIN: {BUYER['gstin']}")
    if spec.po_reference:
        c.drawRightString(W - M, y - 13, f"Your Order Ref: {spec.po_reference}")
    y -= 60

    cols = [("Sl.", 28), ("Particulars", 230), ("HSN", 50), ("Qty", 55), ("Rate", 70), ("Amount", 0)]
    widths = [w for _, w in cols]
    widths[-1] = (W - 2 * M) - sum(widths[:-1])
    c.setLineWidth(0.8)
    c.rect(M, y - 18, W - 2 * M, 18)
    x = M
    c.setFont("Times-Bold", 10)
    for (name, _), w in zip(cols, widths):
        if name in ("Qty", "Rate", "Amount"):
            c.drawRightString(x + w - 5, y - 13, name)
        else:
            c.drawString(x + 5, y - 13, name)
        x += w
    y -= 18
    body_top = y
    for i, ln in enumerate(spec.lines, start=1):
        y -= 16
        x = M
        c.setFont("Times-Roman", 10.5)
        c.drawString(x + 5, y, f"{i}.")
        desc = simpleSplit(ln.description, "Times-Roman", 10.5, widths[1] - 10)
        yy = y
        for dl in desc:
            c.drawString(M + widths[0] + 5, yy, dl)
            yy -= 12
        x = M + widths[0] + widths[1]
        c.drawString(x + 5, y, ln.hsn_sac)
        x += widths[2]
        c.drawRightString(x + widths[3] - 5, y, f"{qty_str(ln.qty)} {ln.unit}")
        x += widths[3]
        c.drawRightString(x + widths[4] - 5, y, inr_plain(ln.unit_price))
        x += widths[4]
        c.drawRightString(x + widths[5] - 5, y, inr_plain(ln.amount))
        y = yy
    y = min(y, body_top - 120)
    c.rect(M, y, W - 2 * M, body_top - y)
    x = M
    for w in widths[:-1]:
        x += w
        c.line(x, y, x, body_top + 18)
    rows = [("Total", inr_plain(spec.subtotal))] + [(k.replace(" @", " @"), val) for k, val in tax_rows(spec)]
    for label, val in rows:
        y -= 15
        c.setFont("Times-Roman", 10.5)
        c.drawRightString(W - M - widths[-1] - 5, y, label)
        c.drawRightString(W - M - 5, y, val)
    y -= 6
    c.line(W - M - widths[-1] - widths[-2], y, W - M, y)
    y -= 15
    c.setFont("Times-Bold", 11.5)
    c.drawRightString(W - M - widths[-1] - 5, y, "Grand Total Rs.")
    c.drawRightString(W - M - 5, y, inr_plain(spec.total))
    y -= 6
    c.line(W - M - widths[-1] - widths[-2], y, W - M, y)
    y -= 22
    y = wrap(c, f"Rupees in words: {words_indian(spec.total).replace('Rupees ', '')}", M, y, W - 2 * M,
             "Times-Italic", 10.5, 13, ink)
    y -= 12
    bank = spec.bank_details
    c.setFont("Times-Bold", 10)
    c.drawString(M, y, "Our Bank:")
    c.setFont("Times-Roman", 10)
    c.drawString(M + 52, y, f"{bank['bank_name']}, A/c No. {bank['account_no']}, IFSC {bank['ifsc']}")
    y -= 30
    c.setFont("Times-Roman", 9)
    c.drawString(M, y, "E. & O.E.   Goods once sold cannot be returned.")
    c.setFont("Times-Bold", 10.5)
    c.drawRightString(W - M, y, f"For {v['legal_name']}")
    c.setFont("Times-Italic", 10)
    c.drawRightString(W - M, y - 48, "Proprietor / Authorised Signatory")


TEMPLATES = {"A": template_a, "B": template_b, "C": template_c, "D": template_d}


def render(spec: InvoiceSpec, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(path), pagesize=A4, invariant=1)
    c.setTitle(f"{spec.doc_title.title()} {spec.invoice_number or ''}".strip())
    c.setAuthor(spec.vendor["legal_name"])
    TEMPLATES[spec.template](c, spec)
    c.showPage()
    c.save()


def write_manifest() -> None:
    import json

    items = [{
        "file": s.file, "scenario": s.scenario, "group": s.group, "title": s.title, "description": s.description,
        "expected_decision": s.expected_decision, "expected_reasons": s.expected_reasons,
        "vendor_id": s.vendor_id, "scanned": s.scan, "template": s.template,
    } for s in SPECS]
    (OUT / "MANIFEST.json").write_text(json.dumps({"order_note": "Run in numeric order after a reset; 04 depends on "
                                                                 "03 and 06 depends on 01.", "scenarios": items},
                                                  indent=2, ensure_ascii=False), encoding="utf-8")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    write_manifest()
    BUILD.mkdir(parents=True, exist_ok=True)
    for spec in SPECS:
        target = (BUILD if spec.scan else OUT) / spec.file
        render(spec, target)
        print(f"rendered {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
