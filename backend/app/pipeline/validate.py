"""Stage 4 — Validate: normalise, then required fields, confidence, arithmetic, dates, bill-to, GST."""
from __future__ import annotations

from datetime import date

from sqlmodel import Session, select

from .. import gstin as gst
from ..config import get_settings
from ..models import Buyer
from ..rules import validation_rules as R
from .normalize import normalize
from .types import RunContext, StageOutcome


def today() -> date:
    s = get_settings().as_of_date
    return date.fromisoformat(s) if s else date.today()


def validate(ctx: RunContext, session: Session) -> StageOutcome:
    inv = normalize(ctx.extraction or {})
    ctx.inv = inv
    buyer = session.exec(select(Buyer)).first()
    p = ctx.policy
    rules = [
        R.r_ext_01_required(inv, p),
        R.r_ext_02_confidence(inv, p),
        R.r_val_01_line_maths(inv, p),
        R.r_val_02_lines_sum(inv, p),
        R.r_val_03_total(inv, p),
        R.r_val_04_dates(inv, today()),
        R.r_val_05_bill_to(inv, buyer.gstin, buyer.legal_name),
        R.r_gst_01_valid(inv),
        R.r_gst_02_tax_type(inv, buyer.state_code, gst.state_code(inv.vendor_gstin) if gst.is_valid_format(
            inv.vendor_gstin) else None, p),
        R.r_gst_03_tax_amount(inv, p),
    ]
    fails = [r for r in rules if r.outcome == "fail"]
    warns = [r for r in rules if r.outcome == "warn"]
    if fails:
        summary = f"{len(fails)} check{'s' if len(fails) > 1 else ''} failed: " + "; ".join(r.title for r in fails)
    elif warns:
        summary = f"All checks passed, {len(warns)} with a note"
    else:
        summary = "Required fields, line maths, totals and GST all check out"
    return StageOutcome(summary=summary, rules=rules, output={"normalized": inv.as_dict()})
