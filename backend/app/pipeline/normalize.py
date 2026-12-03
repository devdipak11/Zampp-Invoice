"""Normalisation: dates -> ISO, amounts -> Decimal, invoice number -> comparison key, GSTIN/bank -> canonical."""
from __future__ import annotations

import re
from datetime import date, datetime
from decimal import Decimal

from .. import gstin as gst
from ..money import maybe_D
from .types import NLine, NormalizedInvoice

DATE_FORMATS = ["%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%d-%B-%Y",
                "%b %d, %Y", "%B %d, %Y", "%d/%m/%y", "%d-%m-%y", "%Y/%m/%d"]


def parse_date(raw: str | None) -> date | None:
    s = (raw or "").strip()
    if not s:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def invoice_number_key(raw: str | None) -> str:
    """Uppercase, separators removed: 'SGP/26-27/0142' -> 'SGP26270142'. Leading zeros are kept on purpose;
    near-identical keys are left to the fuzzy duplicate rule (R-DUP-02)."""
    return re.sub(r"[^0-9A-Z]", "", (raw or "").upper())


def po_key(raw: str | None) -> str:
    """'PO 4501', 'po-4501', 'P.O. No. 4501' -> '4501' (the digits identify a PO)."""
    digits = re.findall(r"\d+", raw or "")
    return max(digits, key=len) if digits else ""


def bank_account(raw: str | None) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", raw or "").upper()


def _q(v) -> Decimal | None:
    d = maybe_D(v)
    return d


def normalize(ext: dict) -> NormalizedInvoice:
    meta = ext.get("field_meta") or {}
    lines = []
    for i, li in enumerate(ext.get("line_items") or [], start=1):
        qty = li.get("qty")
        lines.append(NLine(
            index=i,
            description=(li.get("description") or "").strip(),
            hsn_sac=(li.get("hsn_sac") or "").strip(),
            qty=None if qty in (None, "") else Decimal(str(qty)),
            unit=(li.get("unit") or "").strip(),
            unit_price=_q(li.get("unit_price")),
            amount=_q(li.get("amount")),
            gst_rate=None if li.get("gst_rate") in (None, "") else Decimal(str(li.get("gst_rate"))),
        ))
    vendor = ext.get("vendor") or {}
    bill_to = ext.get("bill_to") or {}
    bank = ext.get("bank") or {}
    zero = Decimal("0.00")
    return NormalizedInvoice(
        document_type=ext.get("document_type") or "other",
        vendor_name=(vendor.get("name") or "").strip(),
        vendor_gstin=gst.normalize(vendor.get("gstin")),
        vendor_email=(vendor.get("email") or "").strip().lower(),
        bill_to_name=(bill_to.get("name") or "").strip(),
        bill_to_gstin=gst.normalize(bill_to.get("gstin")),
        invoice_number=(ext.get("invoice_number") or "").strip(),
        invoice_number_norm=invoice_number_key(ext.get("invoice_number")),
        invoice_date=parse_date(ext.get("invoice_date")),
        invoice_date_raw=(ext.get("invoice_date") or "").strip(),
        due_date=parse_date(ext.get("due_date")),
        po_reference=(ext.get("po_reference") or "").strip(),
        lines=lines,
        subtotal=_q(ext.get("subtotal")),
        cgst=_q(ext.get("cgst")) or zero,
        sgst=_q(ext.get("sgst")) or zero,
        igst=_q(ext.get("igst")) or zero,
        tax_total=_q(ext.get("tax_total")),
        total=_q(ext.get("total")),
        bank_account_no=bank_account(bank.get("account_no")),
        bank_ifsc=bank_account(bank.get("ifsc")),
        notes=(ext.get("notes_on_invoice") or "").strip(),
        confidence={k: float((v or {}).get("confidence", 0.0)) for k, v in meta.items()},
    )
