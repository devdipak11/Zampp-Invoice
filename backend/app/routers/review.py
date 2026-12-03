"""Human review: the queue and the four actions (approve, confirm suggested PO, reject, request info).

An override sets the run's final decision but keeps the machine decision visible. Approvals write the ERP payload
and consume the PO balance (optionally a partial amount, e.g. only what remains on the PO).
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlmodel import Session, select

from .. import events
from ..db import get_session
from ..models import Draft, Invoice, POConsumption, PurchaseOrder, Review, RuleResult, Run, Vendor, utcnow
from ..money import inr
from ..pipeline.explain import SIGNOFF, dumps, erp_payload
from ..pipeline.runner import iso, rebuild_context, run_brief

router = APIRouter(prefix="/api")

OPEN = ("NEEDS_REVIEW", "NEEDS_INFO")


class ReviewIn(BaseModel):
    action: str  # approve | confirm_po | reject | request_info
    note: str
    reviewer_name: str
    confirmed_po: str | None = None
    approved_amount: str | None = None


class ReviewError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def apply_review(session: Session, run_id: int, body: ReviewIn) -> Run:
    run = session.get(Run, run_id)
    if run is None:
        raise ReviewError(404, "Run not found")
    if run.status != "completed":
        raise ReviewError(409, "This run is still processing.")
    if run.final_decision not in OPEN:
        raise ReviewError(409, f"This invoice has already been decided ({run.final_decision}).")
    if body.action not in ("approve", "confirm_po", "reject", "request_info"):
        raise ReviewError(422, "Unknown action.")
    if not body.note.strip():
        raise ReviewError(422, "A note is required for every review decision.")
    if not body.reviewer_name.strip():
        raise ReviewError(422, "Reviewer name is required.")

    inv = session.exec(select(Invoice).where(Invoice.run_id == run_id)).first()
    vendor = session.get(Vendor, run.vendor_id) if run.vendor_id else None
    review = Review(run_id=run_id, reviewer_name=body.reviewer_name.strip(), action=body.action,
                    note=body.note.strip())

    if body.action in ("approve", "confirm_po"):
        if inv is None or vendor is None:
            raise ReviewError(409, "This invoice cannot be approved: the vendor or invoice details are missing.")
        po_number = body.confirmed_po or (run.suggested_po if body.action == "confirm_po" else None) or inv.po_number
        if body.action == "confirm_po" and not po_number:
            raise ReviewError(422, "No PO to confirm.")
        po = session.get(PurchaseOrder, po_number) if po_number else None
        if po_number and po is None:
            raise ReviewError(422, f"{po_number} is not in the PO master.")
        if po is not None and po.vendor_id != vendor.id:
            raise ReviewError(422, f"{po.po_number} belongs to another vendor.")
        amount = inv.total
        if body.approved_amount not in (None, ""):
            try:
                amount = Decimal(str(body.approved_amount).replace(",", "")).quantize(Decimal("0.01"))
            except InvalidOperation:
                raise ReviewError(422, "Approved amount is not a number.")
            if amount <= 0 or (inv.total is not None and amount > inv.total):
                raise ReviewError(422, f"Approved amount must be between ₹0 and the invoice total "
                                       f"{inr(inv.total)}.")
        if po is not None:
            inv.po_number = po.po_number
            inv.po_inferred = False
            session.add(inv)
            if amount is not None:
                session.add(POConsumption(po_number=po.po_number, run_id=run_id, amount=amount, kind="human"))
        review.confirmed_po = po.po_number if po else None
        review.approved_amount = amount
        ctx = rebuild_context(session, run)
        if ctx.inv is not None and ctx.vendor is not None:
            approval = {"type": "human", "by": review.reviewer_name, "at": iso(utcnow()), "note": review.note,
                        "machine_decision": run.decision, "reasons_overridden": run.reason_codes}
            payload = erp_payload(ctx, approval)
            if po is not None:
                payload["invoice"]["po_number"] = po.po_number
            if amount is not None and inv.total is not None and amount != inv.total:
                payload["amounts"]["approved_for_payment"] = f"{amount:.2f}"
                payload["amounts"]["withheld"] = f"{inv.total - amount:.2f}"
            session.add(Draft(run_id=run_id, kind="erp_payload", purpose="approval", to="ERP",
                              subject=f"AP invoice {inv.invoice_number} (approved by {review.reviewer_name})",
                              body=dumps(payload)))
        run.final_decision = "APPROVED"
    elif body.action == "reject":
        run.final_decision = "REJECTED"
        if vendor is not None:
            session.add(Draft(run_id=run_id, kind="vendor_email", purpose="rejection", to=vendor.contact_email,
                              subject=f"Invoice {run.invoice_number or ''} — not accepted".replace("  ", " "),
                              body=f"Dear {vendor.contact_name or 'Sir/Madam'},\n\nWe are unable to accept invoice "
                                   f"{run.invoice_number or '(no number)'} for "
                                   f"{inr(run.total) if run.total is not None else 'the amount shown'}.\n\n"
                                   f"Reason: {review.note}" + SIGNOFF))
    else:  # request_info
        run.final_decision = "NEEDS_INFO"
        if vendor is not None:
            session.add(Draft(run_id=run_id, kind="vendor_email", purpose="needs_info", to=vendor.contact_email,
                              subject=f"Invoice {run.invoice_number or ''} — question from Accounts Payable"
                              .replace("  ", " "),
                              body=f"Dear {vendor.contact_name or 'Sir/Madam'},\n\nRegarding your invoice "
                                   f"{run.invoice_number or '(no number)'} for "
                                   f"{inr(run.total) if run.total is not None else 'the amount shown'}:\n\n"
                                   f"{review.note}\n\nWe will process the invoice once we hear back." + SIGNOFF))
    session.add(review)
    session.add(run)
    session.commit()
    session.refresh(run)
    events.publish_run_event({"type": "run_reviewed", "run_id": run_id, "run": run_brief(run)})
    return run


@router.post("/runs/{run_id}/review")
def review(run_id: int, body: ReviewIn, session: Session = Depends(get_session)):
    try:
        run = apply_review(session, run_id, body)
    except ReviewError as exc:
        raise HTTPException(exc.status, str(exc))
    return run_brief(run)


SEV_RANK = {"critical": 0, "high": 1, "normal": 2, None: 3}


@router.get("/review-queue")
def review_queue(session: Session = Depends(get_session)):
    runs = session.exec(select(Run).where(Run.status == "completed", Run.final_decision.in_(OPEN))).all()
    ids = [x.id for x in runs]
    reviewed_ids = {r.run_id for r in session.exec(select(Review).where(Review.run_id.in_(ids)))}
    rules_by_run: dict[int, dict[str, RuleResult]] = {}
    for rr in session.exec(select(RuleResult).where(RuleResult.run_id.in_(ids))):
        rules_by_run.setdefault(rr.run_id, {})[rr.rule_id] = rr
    items = []
    for r in runs:
        b = run_brief(r)
        rules = r.reason_codes or []
        b["awaiting_vendor"] = r.final_decision == "NEEDS_INFO"
        b["has_review"] = r.id in reviewed_ids
        b["top_reason"] = rules[0] if rules else None
        found = rules_by_run.get(r.id, {})
        b["reasons"] = [{"rule_id": c, "message": found[c].message, "evidence": {k: v for k, v in
                         (found[c].evidence or {}).items() if not k.endswith("_full")}}
                        for c in rules if c in found]
        items.append(b)
    items.sort(key=lambda b: (1 if b["awaiting_vendor"] else 0, SEV_RANK.get(b["severity"], 3), b["created_at"]))
    return {"items": items, "counts": {
        "critical": sum(1 for b in items if b["severity"] == "critical" and not b["awaiting_vendor"]),
        "review": sum(1 for b in items if not b["awaiting_vendor"]),
        "awaiting_vendor": sum(1 for b in items if b["awaiting_vendor"]),
    }}
