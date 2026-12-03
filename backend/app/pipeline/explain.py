"""Stage 9 — Explain & act.

The summary is written by the LLM from the rule results only (EXPLAIN_MODE=llm_then_template), or from a template
when the model is unavailable or EXPLAIN_MODE=template. The decision is already fixed; the text cannot change it.
Vendor emails are templates on purpose (deterministic, nothing invented) and always go to the on-file contact.
On approval: an ERP posting payload is drafted and the PO balance is consumed.
"""
from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

from ..config import CACHE_DIR, get_settings, policy_version
from ..llm.providers import LLMError
from ..llm.router import call_llm
from ..money import inr
from ..rules.catalog import short
from .decide import Decision
from .types import RunContext

GL_BY_CATEGORY = {"goods": "140200 · GRNI clearing (inventory)", "services": "520100 · Services expense"}


# ----------------------------------------------------------------------------------------------- summary
def facts_of(ctx: RunContext) -> dict:
    inv = ctx.inv
    ext = ctx.extraction or {}
    return {
        "vendor_name": ctx.vendor.legal_name if ctx.vendor else ((ext.get("vendor") or {}).get("name") or None),
        "invoice_number": inv.invoice_number if inv else ext.get("invoice_number"),
        "total": inv.total if inv else _total_of(ext),
        "po_number": ctx.match.get("po_number") if ctx.match else None,
        "match_type": ctx.match.get("match_type") if ctx.match else None,
        "lines": len(inv.lines) if inv else 0,
    }


def _total_of(ext: dict) -> Decimal | None:
    t = ext.get("total")
    try:
        return Decimal(str(t)).quantize(Decimal("0.01")) if t not in (None, "") else None
    except Exception:
        return None


def template_summary(ctx: RunContext, d: Decision) -> str:
    f = facts_of(ctx)
    who = f["vendor_name"] or "an unknown supplier"
    num = f" {f['invoice_number']}" if f["invoice_number"] else ""
    amt = f" for {inr(f['total'])}" if f["total"] is not None else ""
    lead = f"Invoice{num} from {who}{amt}"
    by_id = {r.rule_id: r for r in ctx.rules}
    top = [by_id[c] for c in d.reason_codes if c in by_id]
    notes = [n for n in d.notes][:2]

    if d.decision == "AUTO_APPROVED":
        po = f"matches {f['po_number']}" if f["po_number"] else "passed matching"
        mt = f" ({f['match_type'].split(' (')[0]})" if f.get("match_type") else ""
        on = "on its single line" if f["lines"] == 1 else f"on all {f['lines']} lines"
        text = f"Approved automatically. {lead} {po}{mt} {on}, and every check passed."
        if notes:
            text += " Noted: " + " ".join(notes)
        return text
    if d.decision == "REJECTED":
        text = f"Rejected — do not pay. {lead}: {top[0].message if top else 'it failed a blocking check.'}"
        return text
    if d.decision == "NEEDS_INFO":
        return f"Waiting on the vendor. {lead}: {top[0].message if top else ''} A request has been drafted to the " \
               f"vendor's contact on file."
    crit = " (critical risk)" if d.severity == "critical" else ""
    text = f"Held for review{crit}. {lead}: {top[0].message if top else ''}"
    if len(top) > 1:
        text += f" Also flagged: {', '.join(short(r.rule_id).lower() for r in top[1:4])}."
    return text


def llm_prompt(ctx: RunContext, d: Decision) -> str:
    f = facts_of(ctx)
    lines = []
    for r in ctx.rules:
        if r.outcome == "pass" and r.rule_id not in ("R-PO-04", "R-PO-03", "R-VEN-01"):
            continue
        lines.append(f"- {r.rule_id} [{r.outcome}/{r.severity}] {r.message}")
    return (
        "You write the summary shown to an accounts-payable manager for one vendor invoice.\n"
        "The decision has already been made by deterministic rules. Explain it; do not change, soften, or question it.\n"
        "Write 2 to 4 plain-English sentences, no markdown, no bullet points, no headings. Use only the facts below.\n"
        "Lead with what happens to the invoice. Mention amounts with the rupee sign exactly as given.\n\n"
        f"Decision: {d.decision}{' (critical risk)' if d.severity == 'critical' else ''}\n"
        f"Vendor: {f['vendor_name'] or 'unknown'}\nInvoice number: {f['invoice_number'] or 'not printed'}\n"
        f"Total: {inr(f['total']) if f['total'] is not None else 'not printed'}\n"
        f"Purchase order: {f['po_number'] or 'none'}\n"
        + (f"Review question: {d.review_question}\n" if d.review_question else "")
        + "Rule results:\n" + "\n".join(lines)
    )


def _explain_cache_paths(key: str) -> list[Path]:
    return [CACHE_DIR / "explain" / f"{key}.txt", Path(get_settings().storage_dir) / "llm_cache" / "explain" /
            f"{key}.txt"]


def summarize(ctx: RunContext, d: Decision) -> tuple[str, str]:
    mode = get_settings().explain_mode
    if mode == "template" or ctx.simulate:
        return template_summary(ctx, d), "template"
    prompt = llm_prompt(ctx, d)
    key = hashlib.sha256(prompt.encode()).hexdigest()[:32]
    for p in _explain_cache_paths(key):
        if p.exists():
            return p.read_text(encoding="utf-8"), "llm"
    try:
        res = call_llm("explain", lambda p: p.explain(prompt), run_id=ctx.run_id)
        text = " ".join(res.text.split())
        if not (40 <= len(text) <= 1200):
            raise LLMError("bad_response", "summary length out of range")
        out = _explain_cache_paths(key)[1]
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        return text, "llm"
    except LLMError:
        if mode == "llm":
            raise
        return template_summary(ctx, d), "template"


# ----------------------------------------------------------------------------------------------- drafts
def _greeting(vendor) -> str:
    return f"Dear {vendor.contact_name}," if vendor and vendor.contact_name else "Dear Sir/Madam,"


SIGNOFF = "\n\nRegards,\nAccounts Payable\nAcme Foods Pvt Ltd\n(This address is monitored; please reply to this email.)"


def vendor_emails(ctx: RunContext, d: Decision) -> list[dict]:
    v = ctx.vendor
    inv = ctx.inv
    ext = ctx.extraction or {}
    to = v.contact_email if v else None
    number = (inv.invoice_number if inv else ext.get("invoice_number")) or "(no number)"
    amount = inr(inv.total) if inv and inv.total is not None else "(amount not shown)"
    po = (inv.po_reference if inv else ext.get("po_reference")) or (ctx.match.get("po_number") if ctx.match else "")
    by_id = {r.rule_id: r for r in ctx.rules}
    drafts = []

    if d.decision == "NEEDS_INFO" and "R-EXT-01" in by_id:
        labels = by_id["R-EXT-01"].evidence.get("labels", [])
        bullet = "\n".join(f"  • {x[0].upper() + x[1:]}" for x in labels)
        drafts.append(dict(purpose="needs_info", to=to,
                           subject=f"Invoice for {amount}{f' against {po}' if po else ''} — details needed",
                           body=f"{_greeting(v)}\n\nThank you for your invoice for {amount}"
                                f"{f' against our purchase order {po}' if po else ''}. We can't book it yet because "
                                f"the following {'details are' if len(labels) > 1 else 'detail is'} missing:\n\n"
                                f"{bullet}\n\nPlease send a corrected tax invoice that shows "
                                f"{'these' if len(labels) > 1 else 'this'}. We will process it as soon as it arrives."
                                + SIGNOFF))
    if "R-VEN-03" in by_id and by_id["R-VEN-03"].outcome == "fail":
        ev = by_id["R-VEN-03"].evidence
        drafts.append(dict(purpose="bank_verification", to=to,
                           subject=f"Please confirm: bank details on invoice {number}",
                           body=f"{_greeting(v)}\n\nWe received invoice {number} for {amount} asking us to pay into a "
                                f"different bank account (ending {ev.get('invoice_account', '')[-4:]}, IFSC "
                                f"{ev.get('invoice_ifsc')}) from the one we hold for you (ending "
                                f"{ev.get('master_account', '')[-4:]}).\n\nFor your protection we never change bank "
                                f"details based on an invoice or an email. A member of our team will call you on "
                                f"{ev.get('contact_phone') or 'the number we hold on file'} to confirm. If you did not "
                                f"request this change, please tell us immediately — someone may be impersonating your "
                                f"company.\n\nUntil the change is confirmed, payment of this invoice is on hold."
                                + SIGNOFF))
    if d.decision == "REJECTED" and to:
        top = by_id.get(d.reason_codes[0]) if d.reason_codes else None
        rid = top.rule_id if top else ""
        if rid in ("R-DUP-01", "R-DUP-02", "R-DUP-03"):
            orig = top.evidence.get("original_number") or "the original"
            drafts.append(dict(purpose="duplicate_notice", to=to, subject=f"Invoice {number} — already received",
                               body=f"{_greeting(v)}\n\nWe have received invoice {number} for {amount}. It is a copy of "
                                    f"invoice {orig}, which we already have and are processing, so we will not book it "
                                    f"again.\n\nIf payment of {orig} is overdue, please reply and we will check its "
                                    f"status." + SIGNOFF))
        elif rid == "R-VEN-02":
            drafts.append(dict(purpose="rejection", to=to, subject=f"Invoice {number} — account on hold",
                               body=f"{_greeting(v)}\n\nWe have received invoice {number} for {amount}. Your vendor "
                                    f"account with us is currently on hold, so we cannot process invoices at the moment."
                                    f"\n\nPlease contact our procurement team about the status of your account." + SIGNOFF))
        elif rid == "R-DOC-01":
            dt = top.evidence.get("document_type")
            what = {"proforma": "a proforma invoice", "quotation": "a quotation", "credit_note": "a credit note",
                    "statement": "a statement of account"}.get(dt, "a document that is not a tax invoice")
            drafts.append(dict(purpose="rejection", to=to, subject=f"{number} — tax invoice needed",
                               body=f"{_greeting(v)}\n\nThank you for {number}. As this is {what}, we cannot book it "
                                    f"for payment. Please send a GST tax invoice"
                                    + (" once the goods are dispatched" if dt == "proforma" else "") + "."
                                    + SIGNOFF))
    return drafts


def erp_payload(ctx: RunContext, approval: dict) -> dict:
    inv = ctx.inv
    v = ctx.vendor
    lines = []
    for row in (ctx.match or {}).get("lines", []):
        il = next((x for x in inv.lines if x.index == row["invoice_line"]), None)
        if il is None:
            continue
        tax = (il.amount or Decimal(0)) * (il.gst_rate or Decimal(0)) / 100
        lines.append({"line": il.index, "po_line": row.get("po_line"), "description": il.description,
                      "hsn_sac": il.hsn_sac, "quantity": str(il.qty) if il.qty is not None else None,
                      "unit_price": str(il.unit_price) if il.unit_price is not None else None,
                      "taxable_amount": str(il.amount), "gst_rate": str(il.gst_rate) if il.gst_rate else None,
                      "tax_amount": f"{tax:.2f}",
                      "gl_account": GL_BY_CATEGORY.get(ctx.po.category if ctx.po else "goods")})
    due = inv.due_date or (inv.invoice_date + timedelta(days=v.payment_terms_days) if inv.invoice_date else None)
    return {
        "document_type": "AP_INVOICE",
        "company": "Acme Foods Pvt Ltd",
        "vendor": {"id": v.id, "name": v.legal_name, "gstin": v.gstin},
        "invoice": {"number": inv.invoice_number, "date": inv.invoice_date.isoformat() if inv.invoice_date else None,
                    "currency": "INR", "po_number": ctx.match.get("po_number") if ctx.match else None,
                    "grn": (ctx.match or {}).get("grns") or []},
        "lines": lines,
        "taxes": {"cgst": str(inv.cgst), "sgst": str(inv.sgst), "igst": str(inv.igst)},
        "amounts": {"taxable": str(inv.subtotal), "tax": str(inv.tax_total), "total": str(inv.total)},
        "payment": {"due_date": due.isoformat() if due else None, "terms_days": v.payment_terms_days,
                    "pay_to": {"bank": v.bank_name, "account_no": v.bank_account_no, "ifsc": v.ifsc,
                               "source": "vendor master (never the invoice)"}},
        "approval": approval,
        "audit": {"run_id": ctx.run_id, "policy_version": policy_version(ctx.policy),
                  "extraction_source": ctx.extraction_source,
                  "rules_evaluated": len(ctx.rules),
                  "rules_passed": sum(1 for r in ctx.rules if r.outcome == "pass")},
    }


def dumps(obj: dict) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False)
