"""The twelve demo scenarios as data. Used by make_invoices.py (rendering) and to build ground-truth extractions."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "data" / "seed"

VENDORS = {v["id"]: v for v in json.loads((SEED / "vendors.json").read_text(encoding="utf-8"))}
BUYER = json.loads((SEED / "buyer.json").read_text(encoding="utf-8"))
_PO = json.loads((SEED / "purchase_orders.json").read_text(encoding="utf-8"))
PO_LINES: dict[str, list[dict]] = {}
for _l in _PO["lines"]:
    PO_LINES.setdefault(_l["po_number"], []).append(_l)

TWO = Decimal("0.01")


def r2(x: Decimal) -> Decimal:
    return x.quantize(TWO, rounding=ROUND_HALF_UP)


@dataclass
class Line:
    description: str
    hsn_sac: str
    qty: Decimal
    unit: str
    unit_price: Decimal
    gst_rate: Decimal

    @property
    def amount(self) -> Decimal:
        return r2(self.qty * self.unit_price)


@dataclass
class InvoiceSpec:
    file: str
    scenario: str
    title: str
    description: str
    expected_decision: str
    expected_reasons: list[str]
    group: str  # headline | extra
    vendor_id: str
    template: str  # A | B | C | D
    invoice_number: str | None
    invoice_date: date | None
    po_reference: str
    lines: list[Line]
    tax_mode: str  # igst | cgst_sgst
    doc_title: str = "TAX INVOICE"
    document_type: str = "tax_invoice"
    bank: dict | None = None  # override the master bank details
    printed_email: str | None = None  # email printed on the invoice (defaults to master)
    notes: str = ""
    scan: bool = False
    scan_options: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)

    @property
    def vendor(self) -> dict:
        return VENDORS[self.vendor_id]

    @property
    def subtotal(self) -> Decimal:
        return sum((ln.amount for ln in self.lines), Decimal("0.00"))

    @property
    def tax_total(self) -> Decimal:
        return r2(sum((ln.amount * ln.gst_rate / 100 for ln in self.lines), Decimal("0")))

    @property
    def cgst(self) -> Decimal:
        return r2(self.tax_total / 2) if self.tax_mode == "cgst_sgst" else Decimal("0.00")

    @property
    def sgst(self) -> Decimal:
        return self.tax_total - self.cgst if self.tax_mode == "cgst_sgst" else Decimal("0.00")

    @property
    def igst(self) -> Decimal:
        return self.tax_total if self.tax_mode == "igst" else Decimal("0.00")

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.tax_total

    @property
    def due_date(self) -> date | None:
        if not self.invoice_date:
            return None
        return self.invoice_date + timedelta(days=self.vendor["payment_terms_days"])

    @property
    def bank_details(self) -> dict:
        v = self.vendor
        return self.bank or {"bank_name": v["bank_name"], "account_no": v["bank_account_no"], "ifsc": v["ifsc"],
                             "account_name": v["legal_name"]}

    @property
    def email(self) -> str:
        return self.printed_email or self.vendor["contact_email"]


def po_lines(po: str, qty_override: dict[int, int] | None = None, price_override: dict[int, str] | None = None):
    out = []
    for pl in PO_LINES[po]:
        n = pl["line_no"]
        qty = Decimal(str((qty_override or {}).get(n, pl["qty"])))
        price = Decimal((price_override or {}).get(n, pl["unit_price"]))
        out.append(Line(pl["description"], pl["hsn_sac"], qty, pl["unit"], price, Decimal(pl["gst_rate"])))
    return out


D = date.fromisoformat

SPECS: list[InvoiceSpec] = [
    InvoiceSpec(
        file="01_happy_shree_ganesh_PO4501.pdf", scenario="01", group="headline",
        title="Happy path — packaging supplier",
        description="Clean text PDF quoting PO-4501. Three lines match the PO and the goods receipt; IGST 18%.",
        expected_decision="AUTO_APPROVED", expected_reasons=[],
        vendor_id="V001", template="A", invoice_number="SGP/26-27/0142", invoice_date=D("2026-11-08"),
        po_reference="PO-4501", lines=po_lines("PO-4501"), tax_mode="igst",
        extra={"ship_to": "Acme Foods Pvt Ltd — Finished Goods Warehouse, Manesar"},
    ),
    InvoiceSpec(
        file="02_happy_nimbus_saas_PO4510.pdf", scenario="02", group="headline",
        title="Happy path — cloud services",
        description="Services invoice in a different layout. Two-way match against PO-4510 (no goods receipt for services).",
        expected_decision="AUTO_APPROVED", expected_reasons=[],
        vendor_id="V002", template="B", invoice_number="NCS/INV/2611-0387", invoice_date=D("2026-11-30"),
        po_reference="PO-4510", lines=po_lines("PO-4510"), tax_mode="igst",
        extra={"period": "1–30 November 2026"},
    ),
    InvoiceSpec(
        file="03_ec1a_apex_split_1of2_PO4520.pdf", scenario="03", group="headline",
        title="EC1a — split billing, first invoice",
        description="Freight vendor bills 12 of 20 trips (60%) against blanket PO-4520.",
        expected_decision="AUTO_APPROVED", expected_reasons=[],
        vendor_id="V004", template="C", invoice_number="AFL/2627/1183", invoice_date=D("2026-11-12"),
        po_reference="PO-4520", lines=po_lines("PO-4520", qty_override={1: 12}), tax_mode="cgst_sgst",
        extra={"vehicle": "HR55 AK 4471", "lr": "LR 88213–88224", "route": "Gurugram → Bhiwandi"},
    ),
    InvoiceSpec(
        file="04_ec1b_apex_split_2of2_PO4520.pdf", scenario="04", group="headline",
        title="EC1b — split billing, second invoice",
        description="Same PO, 11 more trips. Together the two invoices bill 115% of PO-4520.",
        expected_decision="NEEDS_REVIEW", expected_reasons=["R-PO-04"],
        vendor_id="V004", template="C", invoice_number="AFL/2627/1241", invoice_date=D("2026-11-26"),
        po_reference="PO-4520", lines=po_lines("PO-4520", qty_override={1: 11}), tax_mode="cgst_sgst",
        extra={"vehicle": "HR55 AL 1093", "lr": "LR 88301–88311", "route": "Gurugram → Bhiwandi"},
    ),
    InvoiceSpec(
        file="05_ec2_kaveri_scanned_no_po.pdf", scenario="05", group="headline",
        title="EC2 — phone-scanned, no PO quoted",
        description="Skewed scan from a small supplier. No PO number and one bundled line; the vendor has three open POs.",
        expected_decision="NEEDS_REVIEW", expected_reasons=["R-PO-05"],
        vendor_id="V003", template="D", invoice_number="KOS/482", invoice_date=D("2026-11-18"),
        po_reference="",
        lines=[Line("Office stationery as per order", "4820", Decimal("1"), "lot", Decimal("24850.00"), Decimal("18"))],
        tax_mode="igst", scan=True, scan_options={"angle": -1.6, "seed": 5, "tick": True},
    ),
    InvoiceSpec(
        file="06_ec3_shree_ganesh_resent_scan.pdf", scenario="06", group="headline",
        title="EC3 — resent as a scan",
        description="The invoice from scenario 01, printed, stamped and re-scanned, with the number written SGP-26-27-142.",
        expected_decision="REJECTED", expected_reasons=["R-DUP-02"],
        vendor_id="V001", template="A", invoice_number="SGP-26-27-142", invoice_date=D("2026-11-08"),
        po_reference="PO-4501", lines=po_lines("PO-4501"), tax_mode="igst",
        extra={"ship_to": "Acme Foods Pvt Ltd — Finished Goods Warehouse, Manesar"},
        scan=True, scan_options={"angle": 0.9, "seed": 6, "stamp": "PAYMENT REMINDER\n2ND COPY"},
    ),
    InvoiceSpec(
        file="07_ec4_orion_new_bank.pdf", scenario="07", group="headline",
        title="EC4 — changed bank details",
        description="Everything matches PO-4540 and its receipt, but the bank account differs from the one on file.",
        expected_decision="NEEDS_REVIEW", expected_reasons=["R-VEN-03"],
        vendor_id="V005", template="B", invoice_number="OE/26-27/0917", invoice_date=D("2026-11-10"),
        po_reference="PO-4540", lines=po_lines("PO-4540"), tax_mode="igst",
        bank={"bank_name": "Yes Bank", "account_no": "098763400012281", "ifsc": "YESB0000431",
              "account_name": "Orion Electricals"},
        printed_email="orion.accounts.desk@mailbox.example",
        notes="Kindly update our new bank details for all future payments. Our earlier account is under maintenance.",
    ),
    InvoiceSpec(
        file="08_extra_missing_invoice_no.pdf", scenario="08", group="extra",
        title="Missing invoice number and date",
        description="Services invoice with no invoice number and no invoice date.",
        expected_decision="NEEDS_INFO", expected_reasons=["R-EXT-01"],
        vendor_id="V002", template="B", invoice_number=None, invoice_date=None,
        po_reference="PO-4511", lines=po_lines("PO-4511"), tax_mode="igst",
        extra={"period": "December 2026 – November 2027"},
    ),
    InvoiceSpec(
        file="09_extra_wrong_tax_type.pdf", scenario="09", group="extra",
        title="Wrong GST type",
        description="Haryana supplier billing a Haryana buyer charges IGST instead of CGST + SGST.",
        expected_decision="NEEDS_REVIEW", expected_reasons=["R-GST-02"],
        vendor_id="V007", template="A", invoice_number="AHP/1105/26-27", invoice_date=D("2026-11-15"),
        po_reference="PO-4550", lines=po_lines("PO-4550"), tax_mode="igst",
        extra={"ship_to": "Acme Foods Pvt Ltd — Plant 1, Manesar"},
    ),
    InvoiceSpec(
        file="10_extra_blocked_vendor.pdf", scenario="10", group="extra",
        title="Blocked vendor",
        description="Invoice from Metro Print House, a vendor blocked in the vendor master.",
        expected_decision="REJECTED", expected_reasons=["R-VEN-02"],
        vendor_id="V006", template="D", invoice_number="MPH/26/311", invoice_date=D("2026-11-20"),
        po_reference="PO-4560", lines=po_lines("PO-4560", qty_override={1: 50000}), tax_mode="cgst_sgst",
    ),
    InvoiceSpec(
        file="11_extra_proforma.pdf", scenario="11", group="extra",
        title="Proforma, not a tax invoice",
        description="Document titled 'Proforma Invoice' for cable trays, sent before dispatch.",
        expected_decision="REJECTED", expected_reasons=["R-DOC-01"],
        vendor_id="V005", template="B", invoice_number="PI/26-27/044", invoice_date=D("2026-11-21"),
        po_reference="PO-4541", lines=po_lines("PO-4541"), tax_mode="igst",
        doc_title="PROFORMA INVOICE", document_type="proforma",
        notes="This is a proforma invoice for advance payment. A tax invoice will be issued on dispatch.",
    ),
    InvoiceSpec(
        file="12_extra_price_variance_ok.pdf", scenario="12", group="extra",
        title="Small price variance, within tolerance",
        description="Unit price Rs 0.40 above PO-4502 (0.16%); bills the 80 packs actually received.",
        expected_decision="AUTO_APPROVED", expected_reasons=[],
        vendor_id="V001", template="A", invoice_number="SGP/26-27/0157", invoice_date=D("2026-11-22"),
        po_reference="PO-4502", lines=po_lines("PO-4502", qty_override={1: 80}, price_override={1: "246.40"}),
        tax_mode="igst", extra={"ship_to": "Acme Foods Pvt Ltd — Finished Goods Warehouse, Manesar"},
    ),
]


# --------------------------------------------------------------------------------------------- formatting
def inr_plain(x: Decimal) -> str:
    """1,23,456.00 (Indian grouping, no symbol) — how amounts are printed on the invoices."""
    whole, frac = f"{x:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"{whole}.{frac}"


def qty_str(q: Decimal) -> str:
    return f"{q:,.0f}" if q == q.to_integral_value() else f"{q:.2f}"


_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve",
         "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen", "Eighteen", "Nineteen"]
_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]


def _two(n: int) -> str:
    if n < 20:
        return _ONES[n]
    return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")


def _three(n: int) -> str:
    h, rest = divmod(n, 100)
    parts = []
    if h:
        parts.append(_ONES[h] + " Hundred")
    if rest:
        parts.append(_two(rest))
    return " ".join(parts)


def words_indian(amount: Decimal) -> str:
    rupees = int(amount)
    paise = int((amount - rupees) * 100)
    parts = []
    crore, rupees = divmod(rupees, 10_000_000)
    lakh, rupees = divmod(rupees, 100_000)
    thousand, rupees = divmod(rupees, 1000)
    if crore:
        parts.append(_three(crore) + " Crore")
    if lakh:
        parts.append(_two(lakh) + " Lakh")
    if thousand:
        parts.append(_two(thousand) + " Thousand")
    if rupees:
        parts.append(_three(rupees))
    text = "Rupees " + (" ".join(parts) or "Zero")
    if paise:
        text += f" and {_two(paise)} Paise"
    return text + " Only"


DATE_FORMATS = {"A": "%d-%b-%Y", "B": "%d/%m/%Y", "C": "%d %B %Y", "D": "%d.%m.%Y"}


def fmt_date(d: date | None, template: str) -> str:
    return d.strftime(DATE_FORMATS[template]) if d else ""


# --------------------------------------------------------------------------------------------- ground truth
def ground_truth(spec: InvoiceSpec) -> dict:
    """The §7 extraction a perfect reader would return for this document (used to bootstrap the cache)."""
    v = spec.vendor
    bank = spec.bank_details
    t = spec.template
    lines = [{
        "description": ln.description, "hsn_sac": ln.hsn_sac, "qty": float(ln.qty), "unit": ln.unit,
        "unit_price": f"{ln.unit_price:.2f}", "amount": f"{ln.amount:.2f}", "gst_rate": float(ln.gst_rate),
    } for ln in spec.lines]
    ext = {
        "document_type": spec.document_type,
        "vendor": {"name": v["legal_name"], "gstin": v["gstin"], "address": v["address"], "email": spec.email,
                   "phone": v["contact_phone"]},
        "bill_to": {"name": BUYER["legal_name"], "gstin": BUYER["gstin"]},
        "invoice_number": spec.invoice_number or "",
        "invoice_date": spec.invoice_date.isoformat() if spec.invoice_date else "",
        "due_date": spec.due_date.isoformat() if spec.due_date else "",
        "po_reference": spec.po_reference,
        "currency": "INR",
        "line_items": lines,
        "subtotal": f"{spec.subtotal:.2f}", "cgst": f"{spec.cgst:.2f}", "sgst": f"{spec.sgst:.2f}",
        "igst": f"{spec.igst:.2f}", "tax_total": f"{spec.tax_total:.2f}", "total": f"{spec.total:.2f}",
        "bank": {"account_no": bank["account_no"], "ifsc": bank["ifsc"], "account_name": bank["account_name"]},
        "notes_on_invoice": spec.notes,
    }
    meta = {
        "document_type": (spec.doc_title, 1),
        "vendor_name": (v["legal_name"], 1),
        "vendor_gstin": (v["gstin"], 1),
        "invoice_number": (spec.invoice_number or "", 1),
        "invoice_date": (fmt_date(spec.invoice_date, t), 1),
        "po_reference": (spec.po_reference, 1),
        "subtotal": (inr_plain(spec.subtotal), 1),
        "tax_total": (inr_plain(spec.tax_total), 1),
        "total": (inr_plain(spec.total), 1),
        "bank_account_no": (bank["account_no"], 1),
        "bank_ifsc": (bank["ifsc"], 1),
        "bill_to_gstin": (BUYER["gstin"], 1),
    }
    if spec.notes:
        meta["notes_on_invoice"] = (spec.notes[:60], 1)
    ext["field_meta"] = {k: {"confidence": 1.0, "evidence": ev, "page": pg} for k, (ev, pg) in meta.items()}
    return ext
