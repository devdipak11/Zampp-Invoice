"""Stage 5 — Vendor check: identify the vendor (GSTIN -> name -> alias), status, GSTIN and bank vs master."""
from __future__ import annotations

import re

from rapidfuzz import fuzz
from sqlmodel import Session, select

from .. import gstin as gst
from ..models import Vendor
from ..rules.vendor_rules import r_gst_04_gstin_master, r_ven_01_known, r_ven_02_blocked, r_ven_03_bank, \
    r_ven_04_pending, r_ven_05_email
from .types import RunContext, StageOutcome

SUFFIXES = r"\b(pvt|private|ltd|limited|llp|co|company|inc|corp|corporation|and|the|m/s|ms)\b\.?"


def clean_name(name: str) -> str:
    s = (name or "").lower().replace("&", " and ")
    s = re.sub(SUFFIXES, " ", s)
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def match_vendor(vendors: list[Vendor], name: str, gstin: str, threshold: float) -> tuple[Vendor | None, dict]:
    g = gst.normalize(gstin)
    if g:
        for v in vendors:
            if gst.normalize(v.gstin) == g:
                return v, {"method": "gstin", "score": 100, "matched_on": g}
    cn = clean_name(name)
    best, best_score, best_on = None, 0.0, ""
    if cn:
        for v in vendors:
            score = fuzz.token_sort_ratio(cn, clean_name(v.legal_name))
            if score > best_score:
                best, best_score, best_on = v, score, v.legal_name
        if best and best_score >= threshold:
            return best, {"method": "name", "score": round(best_score, 1), "matched_on": best_on}
        for v in vendors:
            for alias in v.aliases or []:
                score = fuzz.token_sort_ratio(cn, clean_name(alias))
                if score >= threshold:
                    return v, {"method": "alias", "score": round(score, 1), "matched_on": alias}
    return None, {"method": None, "score": round(best_score, 1), "closest": best_on or None}


def vendor_check(ctx: RunContext, session: Session) -> StageOutcome:
    inv = ctx.inv
    ext = ctx.extraction or {}
    name = inv.vendor_name if inv else (ext.get("vendor") or {}).get("name", "")
    gstin = inv.vendor_gstin if inv else gst.normalize((ext.get("vendor") or {}).get("gstin"))
    threshold = float(ctx.policy.get("vendor_match", {}).get("name_similarity", 90))
    vendors = list(session.exec(select(Vendor)).all())
    vendor, how = match_vendor(vendors, name, gstin, threshold)
    ctx.vendor = vendor
    ctx.vendor_match = how
    rules = [r_ven_01_known(vendor, how, name, gstin)]
    if vendor is not None:
        rules.append(r_ven_02_blocked(vendor))
        rules.append(r_ven_04_pending(vendor))
        rules.append(r_gst_04_gstin_master(vendor, gstin, how))
        if inv is not None:
            rules.append(r_ven_03_bank(vendor, inv.bank_account_no, inv.bank_ifsc, inv.notes))
            rules.append(r_ven_05_email(vendor, inv.vendor_email))
    method = {"gstin": "by GSTIN", "name": "by name", "alias": "by alias"}.get(how.get("method"), "")
    if vendor is None:
        summary = f"No vendor in the master matches '{name or 'unnamed supplier'}'"
    else:
        problems = [r for r in rules if r.outcome == "fail"]
        summary = f"Matched {vendor.id} {vendor.legal_name} {method}"
        if problems:
            summary += " · " + "; ".join(r.title.lower() if r.rule_id != "R-VEN-02" else "vendor is blocked"
                                         for r in problems)
    return StageOutcome(summary=summary, rules=rules, output={
        "vendor_id": vendor.id if vendor else None,
        "vendor_name": vendor.legal_name if vendor else None,
        "match": how,
        "status": vendor.status if vendor else None,
        "contact_email": vendor.contact_email if vendor else None,
    })
