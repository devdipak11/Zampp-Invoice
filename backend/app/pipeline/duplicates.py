"""Stage 6 — Duplicate check against invoices from earlier runs."""
from __future__ import annotations

from sqlmodel import Session, select

from ..models import Invoice, Run
from ..rules.duplicate_rules import PriorInvoice, check_duplicates
from .types import RunContext, StageOutcome


def prior_invoices(session: Session, run_id: int) -> list[PriorInvoice]:
    rows = session.exec(select(Invoice, Run).where(Invoice.run_id == Run.id, Invoice.run_id < run_id)).all()
    out = []
    for inv, run in rows:
        if (inv.extraction or {}).get("document_type", "tax_invoice") != "tax_invoice":
            continue
        if "R-SYS-01" in (run.reason_codes or []):
            continue  # a run that hit a system error does not block a retry of the same file
        out.append(PriorInvoice(run_id=run.id, vendor_id=inv.vendor_id, invoice_number=inv.invoice_number,
                                number_norm=inv.invoice_number_norm, total=inv.total, invoice_date=inv.invoice_date,
                                file_hash=run.file_hash, file_name=run.file_name, decision=run.final_decision))
    return sorted(out, key=lambda p: p.run_id)


def duplicate_check(ctx: RunContext, session: Session) -> StageOutcome:
    inv = ctx.inv
    prior = prior_invoices(session, ctx.run_id)
    res = check_duplicates(
        file_hash=ctx.file_hash, vendor_id=ctx.vendor.id if ctx.vendor else None,
        number=inv.invoice_number, number_norm=inv.invoice_number_norm, total=inv.total,
        invoice_date=inv.invoice_date, prior=prior, policy=ctx.policy)
    ctx.duplicate_of = res.duplicate_of
    r = res.rule
    if r.outcome == "fail":
        summary = f"Duplicate of run #{res.duplicate_of}"
    elif r.outcome == "warn":
        summary = f"Possible duplicate of run #{r.evidence.get('original_run')}"
    else:
        summary = f"No duplicate among {len(prior)} earlier invoice{'s' if len(prior) != 1 else ''}"
    return StageOutcome(summary=summary, rules=[r], output={"duplicate_of": res.duplicate_of,
                                                           "compared": len(prior),
                                                           "candidates": (res.candidates or [])[:5]})
