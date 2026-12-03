"""Pure rule functions for stage 4 (Validate): required fields, confidence, arithmetic, dates, GST."""
from __future__ import annotations

from datetime import date
from decimal import Decimal

from .. import gstin as gst
from ..money import inr, q
from ..pipeline.types import NormalizedInvoice, RuleOutcome, fail, passed, warn

FIELD_LABELS = {
    "vendor_name": "vendor name", "invoice_number": "invoice number", "invoice_date": "invoice date",
    "total": "invoice total", "vendor_gstin": "vendor GSTIN", "po_reference": "PO reference",
    "subtotal": "subtotal", "tax_total": "tax total", "bank_account_no": "bank account number",
}


def _present(inv: NormalizedInvoice, field: str) -> bool:
    return {
        "vendor_name": bool(inv.vendor_name),
        "invoice_number": bool(inv.invoice_number),
        "invoice_date": bool(inv.invoice_date_raw),
        "total": inv.total is not None,
        "vendor_gstin": bool(inv.vendor_gstin),
        "subtotal": inv.subtotal is not None,
        "tax_total": inv.tax_total is not None,
    }.get(field, True)


def r_ext_01_required(inv: NormalizedInvoice, policy: dict) -> RuleOutcome:
    critical = policy.get("critical_fields", [])
    missing = [f for f in critical if not _present(inv, f)]
    if missing:
        labels = [FIELD_LABELS.get(f, f) for f in missing]
        return fail("R-EXT-01", f"The invoice does not show its {_join(labels)}. Only the vendor can supply "
                                f"{'these' if len(labels) > 1 else 'this'}.", "high", missing=missing, labels=labels)
    return passed("R-EXT-01", "Vendor name, invoice number, invoice date and total are all on the invoice.")


def r_ext_02_confidence(inv: NormalizedInvoice, policy: dict) -> RuleOutcome:
    threshold = float(policy.get("extraction", {}).get("min_field_confidence", 0.8))
    critical = policy.get("critical_fields", [])
    low = []
    for f in critical:
        if not _present(inv, f):
            continue
        c = inv.confidence.get(f)
        if c is not None and c < threshold:
            low.append({"field": f, "label": FIELD_LABELS.get(f, f), "confidence": round(c, 2)})
    if low:
        parts = [f"{x['label']} ({x['confidence']:.0%})" for x in low]
        return warn("R-EXT-02", f"Read with low confidence: {', '.join(parts)}. Check against the document.", "high",
                    fields=low, threshold=threshold)
    return passed("R-EXT-02", f"All critical fields read with confidence at or above {threshold:.0%}.",
                  threshold=threshold)


def _band(diff: Decimal, policy: dict) -> str:
    t = policy.get("tolerances", {})
    tol = Decimal(str(t.get("total_rounding_inr", 1.0)))
    note = Decimal(str(t.get("rounding_note_inr", 5.0)))
    if diff <= tol:
        return "pass"
    if diff <= note:
        return "warn"
    return "fail"


def r_val_01_line_maths(inv: NormalizedInvoice, policy: dict) -> RuleOutcome:
    bad, notes, checked = [], [], 0
    for ln in inv.lines:
        if ln.qty is None or ln.unit_price is None or ln.amount is None:
            continue
        checked += 1
        expected = q(ln.qty * ln.unit_price)
        diff = abs(expected - ln.amount)
        band = _band(diff, policy)
        item = {"line": ln.index, "qty": str(ln.qty), "rate": str(ln.unit_price), "expected": str(expected),
                "printed": str(ln.amount), "difference": str(q(diff))}
        if band == "fail":
            bad.append(item)
        elif band == "warn":
            notes.append(item)
    if bad:
        x = bad[0]
        return fail("R-VAL-01", f"Line {x['line']}: {x['qty']} × {inr(x['rate'])} = {inr(x['expected'])}, but the "
                                f"invoice shows {inr(x['printed'])}." + (f" ({len(bad) - 1} more line(s) also off.)"
                                                                         if len(bad) > 1 else ""),
                    "high", lines=bad)
    if notes:
        return warn("R-VAL-01", f"Small rounding difference on {len(notes)} line(s) (up to "
                                f"{inr(max(Decimal(n['difference']) for n in notes))}).", "low", lines=notes)
    if checked == 0:
        return passed("R-VAL-01", "No line shows quantity and rate separately; line amounts taken as printed.")
    return passed("R-VAL-01", f"Quantity × rate matches the amount on all {checked} line(s).", lines_checked=checked)


def r_val_02_lines_sum(inv: NormalizedInvoice, policy: dict) -> RuleOutcome:
    amounts = [ln.amount for ln in inv.lines if ln.amount is not None]
    if not amounts:
        return fail("R-VAL-02", "No line amounts could be read, so the subtotal cannot be checked.", "high")
    s = sum(amounts, Decimal("0.00"))
    if inv.subtotal is None:
        return warn("R-VAL-02", f"No subtotal printed; lines add up to {inr(s)}.", "low", lines_sum=str(s))
    diff = abs(s - inv.subtotal)
    band = _band(diff, policy)
    ev = dict(lines_sum=str(s), subtotal=str(inv.subtotal), difference=str(q(diff)))
    if band == "fail":
        return fail("R-VAL-02", f"Lines add up to {inr(s)} but the subtotal says {inr(inv.subtotal)} "
                                f"(difference {inr(diff)}).", "high", **ev)
    if band == "warn":
        return warn("R-VAL-02", f"Lines add up to {inr(s)}; subtotal {inr(inv.subtotal)} — a {inr(diff)} rounding "
                                f"difference.", "low", **ev)
    return passed("R-VAL-02", f"{len(amounts)} line(s) add up to the subtotal of {inr(inv.subtotal)}.", **ev)


def tax_total_of(inv: NormalizedInvoice) -> Decimal:
    if inv.tax_total is not None:
        return inv.tax_total
    return inv.cgst + inv.sgst + inv.igst


def r_val_03_total(inv: NormalizedInvoice, policy: dict) -> RuleOutcome:
    if inv.total is None:
        return fail("R-VAL-03", "No invoice total could be read.", "high")
    sub = inv.subtotal if inv.subtotal is not None else sum(
        (ln.amount for ln in inv.lines if ln.amount is not None), Decimal("0.00"))
    tax = tax_total_of(inv)
    expected = sub + tax
    diff = abs(expected - inv.total)
    band = _band(diff, policy)
    ev = dict(subtotal=str(sub), tax=str(tax), expected=str(expected), total=str(inv.total), difference=str(q(diff)))
    components = inv.cgst + inv.sgst + inv.igst
    if inv.tax_total is not None and components > 0 and abs(components - inv.tax_total) > Decimal("1.00"):
        return fail("R-VAL-03", f"Tax lines add up to {inr(components)} but the tax total says {inr(inv.tax_total)}.",
                    "high", **ev, components=str(components))
    if band == "fail":
        return fail("R-VAL-03", f"Subtotal {inr(sub)} + tax {inr(tax)} = {inr(expected)}, but the invoice total is "
                                f"{inr(inv.total)} (difference {inr(diff)}).", "high", **ev)
    if band == "warn":
        return warn("R-VAL-03", f"Total differs from subtotal + tax by {inr(diff)} (rounding).", "low", **ev)
    return passed("R-VAL-03", f"Subtotal {inr(sub)} + tax {inr(tax)} = total {inr(inv.total)}.", **ev)


def r_val_04_dates(inv: NormalizedInvoice, today: date) -> RuleOutcome:
    if not inv.invoice_date_raw:
        return passed("R-VAL-04", "No invoice date to check (see missing fields).")
    if inv.invoice_date is None:
        return fail("R-VAL-04", f"The invoice date '{inv.invoice_date_raw}' could not be understood as a date.",
                    "high", raw=inv.invoice_date_raw)
    d = inv.invoice_date
    if d > today:
        return fail("R-VAL-04", f"The invoice is dated {d:%d %b %Y}, which is in the future.", "high",
                    invoice_date=d.isoformat(), today=today.isoformat())
    if inv.due_date and inv.due_date < d:
        return warn("R-VAL-04", f"The due date ({inv.due_date:%d %b %Y}) is before the invoice date.", "low",
                    invoice_date=d.isoformat(), due_date=inv.due_date.isoformat())
    age = (today - d).days
    if age > 180:
        return warn("R-VAL-04", f"The invoice is {age} days old.", "low", invoice_date=d.isoformat(), age_days=age)
    return passed("R-VAL-04", f"Dated {d:%d %b %Y} ({age} day{'s' if age != 1 else ''} ago).",
                  invoice_date=d.isoformat(), age_days=age)


def r_val_05_bill_to(inv: NormalizedInvoice, buyer_gstin: str, buyer_name: str) -> RuleOutcome:
    if not inv.bill_to_gstin:
        return warn("R-VAL-05", "The invoice does not show our GSTIN in the bill-to block; input tax credit may be "
                                "at risk.", "low", buyer_gstin=buyer_gstin)
    if inv.bill_to_gstin != gst.normalize(buyer_gstin):
        return fail("R-VAL-05", f"The invoice is billed to GSTIN {inv.bill_to_gstin}, not to {buyer_name} "
                                f"({buyer_gstin}).", "high", billed_gstin=inv.bill_to_gstin, buyer_gstin=buyer_gstin)
    return passed("R-VAL-05", f"Billed to {buyer_name} ({buyer_gstin}).", buyer_gstin=buyer_gstin)


def r_gst_01_valid(inv: NormalizedInvoice) -> RuleOutcome:
    if not inv.vendor_gstin:
        return fail("R-GST-01", "No supplier GSTIN is printed on the invoice; GST input credit cannot be claimed.",
                    "high")
    if not gst.is_valid(inv.vendor_gstin):
        return fail("R-GST-01", gst.explain_invalid(inv.vendor_gstin), "high", gstin=inv.vendor_gstin)
    return passed("R-GST-01", f"GSTIN {inv.vendor_gstin} is well-formed and its check digit is correct.",
                  gstin=inv.vendor_gstin)


def r_gst_02_tax_type(inv: NormalizedInvoice, buyer_state: str, vendor_state: str | None,
                      policy: dict) -> RuleOutcome:
    tol = Decimal(str(policy.get("tolerances", {}).get("total_rounding_inr", 1.0)))
    if not vendor_state:
        return warn("R-GST-02", "The supplier's state could not be determined, so the GST type was not checked.",
                    "low")
    has_igst = inv.igst > 0
    has_cs = inv.cgst > 0 or inv.sgst > 0
    vs_name = gst.STATE_NAMES.get(vendor_state, vendor_state)
    bs_name = gst.STATE_NAMES.get(buyer_state, buyer_state)
    ev = dict(vendor_state=vendor_state, buyer_state=buyer_state, cgst=str(inv.cgst), sgst=str(inv.sgst),
              igst=str(inv.igst))
    if not has_igst and not has_cs:
        if tax_total_of(inv) > 0:
            return warn("R-GST-02", "Tax is charged but not split into CGST/SGST or IGST.", "low", **ev)
        return passed("R-GST-02", "No GST charged on this invoice.", **ev)
    if vendor_state == buyer_state:
        if has_igst:
            return fail("R-GST-02", f"Same-state supply ({vs_name} → {bs_name}) must charge CGST + SGST, but the "
                                    f"invoice charges IGST of {inr(inv.igst)}.", "high", expected="CGST+SGST",
                        charged="IGST", **ev)
        if abs(inv.cgst - inv.sgst) > tol:
            return fail("R-GST-02", f"CGST ({inr(inv.cgst)}) and SGST ({inr(inv.sgst)}) should be equal.", "high",
                        expected="CGST+SGST", **ev)
        return passed("R-GST-02", f"Same-state supply ({vs_name}): CGST + SGST charged, split equally.",
                      expected="CGST+SGST", charged="CGST+SGST", **ev)
    if has_cs:
        return fail("R-GST-02", f"Inter-state supply ({vs_name} → {bs_name}) must charge IGST, but the invoice "
                                f"charges CGST + SGST.", "high", expected="IGST", charged="CGST+SGST", **ev)
    return passed("R-GST-02", f"Inter-state supply ({vs_name} → {bs_name}): IGST charged.", expected="IGST",
                  charged="IGST", **ev)


def r_gst_03_tax_amount(inv: NormalizedInvoice, policy: dict) -> RuleOutcome:
    rated = [ln for ln in inv.lines if ln.amount is not None and ln.gst_rate is not None]
    tax = tax_total_of(inv)
    if not rated:
        return warn("R-GST-03", "GST rates are not printed per line, so the tax amount could not be recomputed.",
                    "low", tax=str(tax))
    expected = q(sum((ln.amount * ln.gst_rate / 100 for ln in rated), Decimal("0")))
    diff = abs(expected - tax)
    rates = sorted({f"{ln.gst_rate.normalize():f}%" for ln in rated})
    ev = dict(expected=str(expected), charged=str(tax), difference=str(q(diff)), rates=rates)
    band = _band(diff, policy)
    if band == "fail":
        return fail("R-GST-03", f"GST at {', '.join(rates)} on the lines should be {inr(expected)}, but "
                                f"{inr(tax)} is charged (difference {inr(diff)}).", "high", **ev)
    if band == "warn":
        return warn("R-GST-03", f"GST differs from the recomputed amount by {inr(diff)} (rounding).", "low", **ev)
    return passed("R-GST-03", f"GST of {inr(tax)} matches {', '.join(rates)} on the taxable value.", **ev)


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
