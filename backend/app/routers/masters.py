"""Read-only reference data: vendors, purchase orders (with consumed / remaining), goods receipts, rule catalogue."""
from __future__ import annotations

from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from sqlmodel import Session, select

from ..db import get_session
from ..models import Buyer, GoodsReceipt, POConsumption, POLine, PurchaseOrder, Run, Vendor
from ..rules.catalog import RULES

router = APIRouter(prefix="/api")


def _m(v):
    return f"{v:.2f}" if v is not None else None


def _q(v):
    return f"{v.normalize():f}" if v is not None else None


@router.get("/masters/{kind}")
def masters(kind: str, session: Session = Depends(get_session)):
    if kind == "vendors":
        runs = session.exec(select(Run).where(Run.status == "completed")).all()
        out = []
        for v in session.exec(select(Vendor).order_by(Vendor.id)).all():
            mine = [r for r in runs if r.vendor_id == v.id]
            out.append({**v.model_dump(), "invoices": len(mine),
                        "value": _m(sum((r.total for r in mine if r.total is not None), Decimal("0.00")))})
        buyer = session.exec(select(Buyer)).first()
        return {"items": out, "buyer": buyer.model_dump() if buyer else None}
    if kind == "pos":
        lines = session.exec(select(POLine).order_by(POLine.po_number, POLine.line_no)).all()
        grns = session.exec(select(GoodsReceipt)).all()
        cons = session.exec(select(POConsumption).order_by(POConsumption.id)).all()
        vendors = {v.id: v.legal_name for v in session.exec(select(Vendor)).all()}
        out = []
        for po in session.exec(select(PurchaseOrder).order_by(PurchaseOrder.po_number)).all():
            consumed = sum((c.amount for c in cons if c.po_number == po.po_number), Decimal("0.00"))
            rec: dict[int, Decimal] = {}
            for g in grns:
                if g.po_number == po.po_number:
                    rec[g.line_no] = rec.get(g.line_no, Decimal(0)) + g.qty_received
            out.append({
                "po_number": po.po_number, "vendor_id": po.vendor_id, "vendor_name": vendors.get(po.vendor_id),
                "title": po.title, "issue_date": po.issue_date.isoformat(), "status": po.status,
                "category": po.category, "subtotal": _m(po.subtotal), "tax_total": _m(po.tax_total),
                "total": _m(po.total), "consumed": _m(consumed), "remaining": _m(po.total - consumed),
                "consumed_pct": round(float(consumed / po.total * 100), 1) if po.total else 0,
                "lines": [{"line_no": ln.line_no, "sku": ln.sku, "description": ln.description, "hsn_sac": ln.hsn_sac,
                           "qty": _q(ln.qty), "unit": ln.unit, "unit_price": _m(ln.unit_price),
                           "gst_rate": _q(ln.gst_rate), "received": _q(rec.get(ln.line_no)) if po.category == "goods"
                           else None} for ln in lines if ln.po_number == po.po_number],
                "consumption": [{"run_id": c.run_id, "amount": _m(c.amount), "kind": c.kind} for c in cons
                                if c.po_number == po.po_number],
                "grns": sorted({g.grn_id for g in grns if g.po_number == po.po_number}),
            })
        return {"items": out}
    if kind == "grns":
        lines = {(ln.po_number, ln.line_no): ln for ln in session.exec(select(POLine)).all()}
        out = []
        for g in session.exec(select(GoodsReceipt).order_by(GoodsReceipt.grn_id, GoodsReceipt.line_no)).all():
            ln = lines.get((g.po_number, g.line_no))
            out.append({"grn_id": g.grn_id, "po_number": g.po_number, "line_no": g.line_no,
                        "description": ln.description if ln else None, "qty_ordered": _q(ln.qty) if ln else None,
                        "qty_received": _q(g.qty_received), "unit": ln.unit if ln else None,
                        "received_date": g.received_date.isoformat(),
                        "partial": bool(ln and g.qty_received < ln.qty)})
        return {"items": out}
    raise HTTPException(404, "Unknown reference data")


@router.get("/rules")
def rules():
    return {"items": [{"rule_id": k, **v} for k, v in RULES.items()]}
