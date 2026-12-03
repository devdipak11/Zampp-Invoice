"""Stage 7 — PO & receipt match: explicit or inferred PO, line-level 2-way / 3-way match, cumulative billing."""
from __future__ import annotations

from decimal import Decimal

from sqlmodel import Session, select

from ..models import GoodsReceipt, POConsumption, POLine, PurchaseOrder
from ..rules.po_rules import POData, POLineData, match_lines, pick_suggestion, r_po_04_cumulative, \
    r_po_05_inferred, score_candidates
from .normalize import po_key
from .types import RunContext, StageOutcome, fail, passed, warn


def consumed_on(session: Session, po_number: str, run_id: int, simulate: bool) -> Decimal:
    stmt = select(POConsumption).where(POConsumption.po_number == po_number, POConsumption.run_id != run_id)
    if simulate:
        stmt = stmt.where(POConsumption.run_id < run_id)
    return sum((c.amount for c in session.exec(stmt).all()), Decimal("0.00"))


def load_po(session: Session, po: PurchaseOrder, run_id: int, simulate: bool) -> POData:
    lines = session.exec(select(POLine).where(POLine.po_number == po.po_number).order_by(POLine.line_no)).all()
    grns = session.exec(select(GoodsReceipt).where(GoodsReceipt.po_number == po.po_number)).all()
    received: dict[int, Decimal] = {}
    for g in grns:
        received[g.line_no] = received.get(g.line_no, Decimal(0)) + g.qty_received
    return POData(
        po_number=po.po_number, vendor_id=po.vendor_id, title=po.title, issue_date=po.issue_date,
        subtotal=po.subtotal, total=po.total, status=po.status, category=po.category,
        lines=[POLineData(line_no=ln.line_no, description=ln.description, sku=ln.sku, qty=ln.qty, unit=ln.unit,
                          unit_price=ln.unit_price, gst_rate=ln.gst_rate, hsn_sac=ln.hsn_sac) for ln in lines],
        received=received, grn_ids=sorted({g.grn_id for g in grns}),
        consumed=consumed_on(session, po.po_number, run_id, simulate),
    )


def find_po(session: Session, reference: str) -> PurchaseOrder | None:
    key = po_key(reference)
    if not key:
        return None
    for po in session.exec(select(PurchaseOrder)).all():
        if po_key(po.po_number) == key:
            return po
    return None


def po_match(ctx: RunContext, session: Session) -> StageOutcome:
    inv = ctx.inv
    p = ctx.policy
    require_po = bool(p.get("approval", {}).get("require_po", True))
    rules = []
    output: dict = {"po_number": None, "po_inferred": False, "candidates": [], "lines": [], "consumption": None}
    vendor = ctx.vendor
    po_row: PurchaseOrder | None = None
    inferred = False

    def infer() -> tuple[dict | None, list[dict]]:
        if vendor is None:
            return None, []
        open_pos = session.exec(select(PurchaseOrder).where(PurchaseOrder.vendor_id == vendor.id,
                                                            PurchaseOrder.status == "open")).all()
        data = [load_po(session, x, ctx.run_id, ctx.simulate) for x in open_pos]
        cands = score_candidates(inv.total, inv.invoice_date, inv.lines, data, p)
        return pick_suggestion(cands, p), cands

    if inv.po_reference:
        po_row = find_po(session, inv.po_reference)
        if po_row is None:
            suggestion, cands = infer()
            output["candidates"] = cands
            rules.append(fail("R-PO-01", f"The invoice quotes {inv.po_reference}, which is not in the PO master."
                                         + (f" {suggestion['po_number']} looks like the right one." if suggestion
                                            else ""), "high", quoted=inv.po_reference,
                              suggested=suggestion["po_number"] if suggestion else None))
            if suggestion:
                ctx.match = output
                output["suggested_po"] = suggestion["po_number"]
            return StageOutcome(summary=f"{inv.po_reference} not found", rules=rules, output=output)
        if vendor is not None and po_row.vendor_id != vendor.id:
            rules.append(fail("R-PO-01", f"{po_row.po_number} belongs to vendor {po_row.vendor_id}, not "
                                         f"{vendor.legal_name}.", "high", po=po_row.po_number,
                              po_vendor=po_row.vendor_id, invoice_vendor=vendor.id))
            return StageOutcome(summary=f"{po_row.po_number} belongs to another vendor", rules=rules, output=output)
        if po_row.status != "open":
            rules.append(fail("R-PO-01", f"{po_row.po_number} is {po_row.status}; no further invoices should be billed "
                                         f"against it.", "high", po=po_row.po_number, status=po_row.status))
            return StageOutcome(summary=f"{po_row.po_number} is {po_row.status}", rules=rules, output=output)
        rules.append(passed("R-PO-01", f"Quotes {po_row.po_number} ({po_row.title}), an open PO of this vendor.",
                            po=po_row.po_number))
    else:
        if not require_po:
            rules.append(warn("R-PO-01", "No PO quoted; policy allows invoices without a PO.", "low"))
            return StageOutcome(summary="No PO quoted (allowed by policy)", rules=rules, output=output)
        suggestion, cands = infer()
        output["candidates"] = cands
        if vendor is None:
            rules.append(fail("R-PO-01", "No PO quoted, and the vendor is unknown, so no PO can be suggested.", "high"))
            return StageOutcome(summary="No PO quoted", rules=rules, output=output)
        if suggestion is None:
            listed = ", ".join(f"{c['po_number']} ({c['score']:.2f})" for c in cands[:3]) or "none open"
            rules.append(fail("R-PO-01", f"No PO quoted and no open PO of {vendor.legal_name} is a clear match "
                                         f"(candidates: {listed}). Pick the right PO or reject.", "high",
                              candidates=cands[:5]))
            return StageOutcome(summary=f"No PO quoted · {len(cands)} candidate PO(s), none clear", rules=rules,
                                output=output)
        po_row = session.get(PurchaseOrder, suggestion["po_number"])
        inferred = True
        runner_up = cands[1] if len(cands) > 1 else None
        rules.append(warn("R-PO-01", f"No PO quoted on the invoice; {suggestion['po_number']} inferred.", "info",
                          inferred=suggestion["po_number"]))
        rules.append(r_po_05_inferred(suggestion, runner_up, p))
        output["suggested_po"] = suggestion["po_number"]

    po = load_po(session, po_row, ctx.run_id, ctx.simulate)
    ctx.po = po_row
    ctx.po_inferred = inferred
    rows, line_rules = match_lines(inv.lines, po, p, inv.subtotal)
    rules.extend(line_rules)
    cum_rule, consumption = r_po_04_cumulative(inv.total, po, p)
    rules.append(cum_rule)
    match_type = "3-way (PO + goods receipt)" if po.category == "goods" else "2-way (PO only, services)"
    output.update({"po_number": po.po_number, "po_title": po.title, "po_inferred": inferred, "lines": rows,
                   "consumption": consumption, "match_type": match_type, "grns": po.grn_ids,
                   "po_category": po.category})
    ctx.match = output
    ok_lines = sum(1 for r in rows if r["status"] in ("ok", "bundled"))
    issues = [r for r in rules if r.outcome == "fail"]
    if issues:
        summary = f"{po.po_number}: " + "; ".join(r.title.lower() for r in issues)
        if cum_rule.outcome == "fail":
            summary = f"{po.po_number}: would reach {consumption['pct_after']}% of the PO"
    elif inferred:
        summary = f"Suggested {po.po_number} · {ok_lines}/{len(rows)} lines match"
    else:
        summary = f"{po.po_number} · {ok_lines}/{len(rows)} lines within tolerance · {match_type.split(' (')[0]}"
    return StageOutcome(summary=summary, rules=rules, output=output)
