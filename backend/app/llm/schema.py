"""The extraction contract: the schema sent to the model and the Pydantic model its answer must pass."""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DOC_TYPES = ["tax_invoice", "proforma", "quotation", "credit_note", "statement", "other"]

# Fields the model reports confidence + verbatim evidence for.
META_FIELDS = [
    "document_type", "vendor_name", "vendor_gstin", "bill_to_gstin", "invoice_number", "invoice_date",
    "po_reference", "subtotal", "tax_total", "total", "bank_account_no", "bank_ifsc", "notes_on_invoice",
]


def _num(v: Any) -> Decimal | None:
    if v is None:
        return None
    if isinstance(v, Decimal):
        return v
    if isinstance(v, (int, float)):
        return Decimal(str(v))
    s = str(v).replace(",", "").replace("₹", "").replace("Rs.", "").replace("INR", "").strip()
    if not s:
        return None
    try:
        return Decimal(s)
    except Exception:
        return None


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore")


class VendorBlock(_Base):
    name: str = ""
    gstin: str = ""
    address: str = ""
    email: str = ""
    phone: str = ""


class BillTo(_Base):
    name: str = ""
    gstin: str = ""


class Bank(_Base):
    account_no: str = ""
    ifsc: str = ""
    account_name: str = ""


class LineItem(_Base):
    description: str = ""
    hsn_sac: str = ""
    qty: Decimal | None = None
    unit: str = ""
    unit_price: Decimal | None = None
    amount: Decimal | None = None
    gst_rate: Decimal | None = None

    @field_validator("qty", "unit_price", "amount", "gst_rate", mode="before")
    @classmethod
    def _numbers(cls, v: Any) -> Decimal | None:
        return _num(v)

    @field_validator("description", "hsn_sac", "unit", mode="before")
    @classmethod
    def _strs(cls, v: Any) -> str:
        return "" if v is None else str(v)


class FieldMeta(_Base):
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    evidence: str = ""
    page: int = 1


class Extraction(_Base):
    document_type: Literal["tax_invoice", "proforma", "quotation", "credit_note", "statement", "other"] = "other"
    vendor: VendorBlock = VendorBlock()
    bill_to: BillTo = BillTo()
    invoice_number: str = ""
    invoice_date: str = ""
    due_date: str = ""
    po_reference: str = ""
    currency: str = "INR"
    line_items: list[LineItem] = []
    subtotal: Decimal | None = None
    cgst: Decimal | None = None
    sgst: Decimal | None = None
    igst: Decimal | None = None
    tax_total: Decimal | None = None
    total: Decimal | None = None
    bank: Bank = Bank()
    notes_on_invoice: str = ""
    field_meta: dict[str, FieldMeta] = {}

    @field_validator("subtotal", "cgst", "sgst", "igst", "tax_total", "total", mode="before")
    @classmethod
    def _numbers(cls, v: Any) -> Decimal | None:
        return _num(v)

    @field_validator("document_type", mode="before")
    @classmethod
    def _doc_type(cls, v: Any) -> str:
        t = re.sub(r"[^a-z]+", "_", str(v or "").lower()).strip("_")
        aliases = {"invoice": "tax_invoice", "gst_invoice": "tax_invoice", "tax_invoice": "tax_invoice",
                   "proforma_invoice": "proforma", "pro_forma": "proforma", "pro_forma_invoice": "proforma",
                   "quote": "quotation", "estimate": "quotation", "credit_memo": "credit_note",
                   "statement_of_account": "statement", "bill": "tax_invoice", "retail_invoice": "tax_invoice"}
        t = aliases.get(t, t)
        return t if t in DOC_TYPES else "other"

    @field_validator("invoice_number", "invoice_date", "due_date", "po_reference", "currency", "notes_on_invoice",
                     mode="before")
    @classmethod
    def _none_to_empty(cls, v: Any) -> str:
        return "" if v is None else str(v)

    @field_validator("field_meta", mode="before")
    @classmethod
    def _meta_list_to_dict(cls, v: Any) -> Any:
        # The model returns a list (schema-friendly); the cache stores a dict. Accept both.
        if isinstance(v, list):
            out = {}
            for item in v:
                if isinstance(item, dict) and item.get("field"):
                    out[item["field"]] = {k: item.get(k) for k in ("confidence", "evidence", "page") if
                                          item.get(k) is not None}
            return out
        return v or {}

    def to_json(self) -> dict:
        """JSON-safe dict with money as 2dp strings."""
        data = self.model_dump(mode="python")

        def conv(x: Any) -> Any:
            if isinstance(x, Decimal):
                return f"{x:.2f}" if x == x.quantize(Decimal("0.01")) else str(x)
            if isinstance(x, dict):
                return {k: conv(v) for k, v in x.items()}
            if isinstance(x, list):
                return [conv(v) for v in x]
            return x

        return conv(data)


def _s(t: str, **kw) -> dict:
    return {"type": t, **kw}


_NUM = _s("NUMBER", nullable=True)

# Gemini response_schema (OpenAPI subset). field_meta is a list because map types are not supported.
GEMINI_SCHEMA: dict = _s("OBJECT", properties={
    "document_type": _s("STRING", enum=DOC_TYPES),
    "vendor": _s("OBJECT", properties={k: _s("STRING") for k in ("name", "gstin", "address", "email", "phone")}),
    "bill_to": _s("OBJECT", properties={k: _s("STRING") for k in ("name", "gstin")}),
    "invoice_number": _s("STRING"),
    "invoice_date": _s("STRING", description="YYYY-MM-DD, or empty string if not printed"),
    "due_date": _s("STRING", description="YYYY-MM-DD, or empty string if not printed"),
    "po_reference": _s("STRING", description="Exactly as printed; empty string if none. Never guess."),
    "currency": _s("STRING"),
    "line_items": _s("ARRAY", items=_s("OBJECT", properties={
        "description": _s("STRING"), "hsn_sac": _s("STRING"), "qty": _NUM, "unit": _s("STRING"),
        "unit_price": _NUM, "amount": _NUM, "gst_rate": _NUM,
    })),
    "subtotal": _NUM, "cgst": _NUM, "sgst": _NUM, "igst": _NUM, "tax_total": _NUM, "total": _NUM,
    "bank": _s("OBJECT", properties={k: _s("STRING") for k in ("account_no", "ifsc", "account_name")}),
    "notes_on_invoice": _s("STRING"),
    "field_meta": _s("ARRAY", items=_s("OBJECT", properties={
        "field": _s("STRING", enum=META_FIELDS),
        "confidence": _s("NUMBER"),
        "evidence": _s("STRING"),
        "page": _s("INTEGER"),
    }, required=["field", "confidence", "evidence", "page"])),
}, required=["document_type", "vendor", "invoice_number", "invoice_date", "po_reference", "line_items", "total",
             "field_meta"])

SYSTEM_PROMPT = f"""You read vendor invoices for an accounts-payable team in India and return JSON only.

Rules:
- Extract only what is printed on the document. If a field is absent, return an empty string (or null for numbers)
  and report confidence 1.0 that it is absent, with empty evidence.
- Never infer or invent a PO number, invoice number or date. If no purchase order reference is printed, po_reference is "".
- Keep bundled line items bundled; do not invent a breakdown.
- Numbers are plain decimals without commas or currency symbols (Indian 1,23,456.00 -> 123456.00). gst_rate is a percent (18 for 18%).
- Dates in YYYY-MM-DD.
- document_type: tax_invoice only if the document is a GST tax invoice / invoice raised for payment. Use proforma,
  quotation, credit_note or statement when the document says so; other for anything that is not an invoice.
- vendor is the supplier who issued the document; bill_to is the customer it is addressed to.
- bank: the supplier's bank account number and IFSC exactly as printed (digits only for the account number).
- notes_on_invoice: any free-text note to the customer (for example about changed bank details), verbatim.
- field_meta: one entry for each of these fields: {", ".join(META_FIELDS)}.
  confidence is 0-1 (how sure you are the value is read correctly; lower it for blurry, handwritten or ambiguous text);
  evidence is the verbatim text on the page the value came from (short); page is 1-based.
"""

USER_PROMPT = "Extract this document into the JSON schema."
