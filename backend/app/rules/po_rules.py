"""Pure PO / receipt matching rules for stage 7: PO resolution and inference, line matching, price and quantity
tolerances (two- and three-way), and cumulative billing across invoices."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz

from ..money import inr, q
from ..pipeline.types import NLine, RuleOutcome, fail, passed, warn

LINE_MATCH_MIN = 70.0


@dataclass
class POLineData:
    line_no: int
    description: str
    sku: str
    qty: Decimal
    unit: str
    unit_price: Decimal
    gst_rate: Decimal
    hsn_sac: str = ""


@dataclass
class POData:
    po_number: str
    vendor_id: str
    title: str
    issue_date: date
    subtotal: Decimal
    total: Decimal
    status: str
    category: str
    lines: list[POLineData]
    received: dict[int, Decimal] = field(default_factory=dict)  # line_no -> qty received (GRN)
    grn_ids: list[str] = field(default_factory=list)
    consumed: Decimal = Decimal("0.00")  # previously billed (approved) against this PO

    @property
    def remaining(self) -> Decimal:
        return self.total - self.consumed


def _clean(s: str) -> str:
    s = (s or "").lower()
    s = re.sub(r"[^a-z0-9 ]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def desc_similarity(a: str, b: str) -> float:
    return float(fuzz.token_set_ratio(_clean(a), _clean(b)))


# ----------------------------------------------------------------------------------------------- inference
def score_candidates(inv_total: Decimal | None, inv_date: date | None, inv_lines: list[NLine],
                     open_pos: list[POData], policy: dict) -> list[dict]:
    w = policy.get("po_inference", {}).get("weights", {"amount": 0.5, "description": 0.3, "date": 0.2})
    wa, wd, wt = float(w.get("amount", 0.5)), float(w.get("description", 0.3)), float(w.get("date", 0.2))
    out = []
    for po in open_pos:
        rem = po.remaining
        if inv_total is None or rem <= 0:
            amount = 0.0
        else:
            amount = max(0.0, 1.0 - float(abs(inv_total - rem) / max(inv_total, rem)))
        texts = [po.title] + [ln.description for ln in po.lines]
        if inv_lines:
            per_line = [max(desc_similarity(il.description, t) for t in texts) for il in inv_lines]
            description = sum(per_line) / len(per_line) / 100.0
        else:
            description = 0.0
        if inv_date is None:
            date_s = 0.5
        else:
            date_s = 1.0 if po.issue_date <= inv_date else 0.0
        score = wa * amount + wd * description + wt * date_s
        reasons = []
        reasons.append(f"amount {'matches' if amount > 0.99 else f'{amount:.0%} close to'} the PO balance of {inr(rem)}"
                       if inv_total is not None else "no total to compare")
        reasons.append(f"descriptions {description:.0%} similar")
        reasons.append("PO issued before the invoice" if date_s == 1.0 else
                       ("PO issued after the invoice date" if date_s == 0.0 else "invoice date unknown"))
        out.append({"po_number": po.po_number, "title": po.title, "score": round(score, 3),
                    "components": {"amount": round(amount, 3), "description": round(description, 3),
                                   "date": date_s},
                    "remaining": str(rem), "issue_date": po.issue_date.isoformat(), "reasons": reasons})
    return sorted(out, key=lambda c: c["score"], reverse=True)


def pick_suggestion(candidates: list[dict], policy: dict) -> dict | None:
    cfg = policy.get("po_inference", {})
    min_score, min_margin = float(cfg.get("min_score", 0.75)), float(cfg.get("min_margin", 0.15))
    if not candidates or candidates[0]["score"] < min_score:
        return None
    if len(candidates) > 1 and candidates[0]["score"] - candidates[1]["score"] < min_margin:
        return None
    return candidates[0]


def r_po_05_inferred(suggestion: dict, runner_up: dict | None, policy: dict) -> RuleOutcome:
    auto = bool(policy.get("approval", {}).get("auto_approve_inferred_po", False))
    margin = f"; next best {runner_up['po_number']} scores {runner_up['score']:.2f}" if runner_up else ""
    msg = (f"No PO was quoted. {suggestion['po_number']} ({suggestion['title']}) is the best match with score "
           f"{suggestion['score']:.2f}: {', '.join(suggestion['reasons'])}{margin}.")
    if auto:
        return warn("R-PO-05", msg + " Policy allows approving on an inferred PO.", "low", suggested=suggestion,
                    runner_up=runner_up)
    return warn("R-PO-05", msg + " Confirm the PO to approve.", "high", suggested=suggestion, runner_up=runner_up)


# ----------------------------------------------------------------------------------------------- line matching
def price_tolerance(po_price: Decimal, policy: dict) -> Decimal:
    t = policy.get("tolerances", {})
    pct = Decimal(str(t.get("unit_price_pct", 2.0)))
    absolute = Decimal(str(t.get("unit_price_abs_inr", 500)))
    return q(min(po_price * pct / 100, absolute))


def match_lines(inv_lines: list[NLine], po: POData, policy: dict, inv_subtotal: Decimal | None) -> tuple[
        list[dict], list[RuleOutcome]]:
    """Assign invoice lines to PO lines (greedy by description similarity), then check price and quantity."""
    goods = po.category == "goods"
    pairs = []
    for il in inv_lines:
        for pl in po.lines:
            s = desc_similarity(il.description, pl.description)
            if il.hsn_sac and pl.hsn_sac and il.hsn_sac[:4] == pl.hsn_sac[:4]:
                s += 5
            pairs.append((s, il.index, pl.line_no))
    pairs.sort(reverse=True)
    assigned: dict[int, tuple[int, float]] = {}
    used_po: set[int] = set()
    for s, ii, pl_no in pairs:
        if s < LINE_MATCH_MIN or ii in assigned or pl_no in used_po:
            continue
        assigned[ii] = (pl_no, s)
        used_po.add(pl_no)

    po_by_no = {pl.line_no: pl for pl in po.lines}
    rows: list[dict] = []
    price_fail, price_note, qty_fail, unmatched = [], [], [], []

    # Bundled: a single unmatched line whose amount equals the PO's taxable value (e.g. "stationery as per order").
    if len(inv_lines) == 1 and not assigned and len(po.lines) >= 1:
        il = inv_lines[0]
        amt = il.amount if il.amount is not None else inv_subtotal
        tol = max(Decimal("1.00"), q(po.subtotal * Decimal("0.005")))
        if amt is not None and abs(amt - po.subtotal) <= tol:
            not_received = [pl for pl in po.lines if goods and po.received.get(pl.line_no, Decimal(0)) < pl.qty]
            rows.append({"invoice_line": il.index, "description": il.description, "po_line": "all",
                         "po_description": f"All {len(po.lines)} PO lines (bundled)", "similarity": None,
                         "invoice_amount": str(amt), "po_amount": str(po.subtotal), "status": "bundled"})
            rules = [warn("R-PO-06", f"Billed as one bundled line ('{il.description}') for {inr(amt)}; matched "
                                     f"against the PO's total of {inr(po.subtotal)} instead of line by line.", "low",
                          bundled=True, amount=str(amt), po_subtotal=str(po.subtotal)),
                     passed("R-PO-02", "Bundled line equals the PO value, so no unit-price variance.",
                            bundled=True)]
            if not_received:
                rules.append(fail("R-PO-03", f"{len(not_received)} PO line(s) not fully received yet; a bundled "
                                             f"invoice can only be paid once everything has arrived.", "high",
                                  lines=[pl.line_no for pl in not_received]))
            elif goods:
                rules.append(passed("R-PO-03", f"Everything on {po.po_number} has been received "
                                               f"({', '.join(po.grn_ids)}).", grns=po.grn_ids))
            else:
                rules.append(passed("R-PO-03", "Services: quantities checked against the PO (two-way)."))
            return rows, rules

    for il in inv_lines:
        if il.index not in assigned:
            unmatched.append(il)
            rows.append({"invoice_line": il.index, "description": il.description, "po_line": None,
                         "status": "unmatched", "invoice_amount": str(il.amount) if il.amount is not None else None})
            continue
        pl_no, sim = assigned[il.index]
        pl = po_by_no[pl_no]
        price = il.unit_price
        if price is None and il.amount is not None and il.qty:
            price = q(il.amount / il.qty)
        tol = price_tolerance(pl.unit_price, policy)
        row = {"invoice_line": il.index, "description": il.description, "po_line": pl_no,
               "po_description": pl.description, "similarity": round(min(sim, 100.0), 1),
               "invoice_qty": str(il.qty) if il.qty is not None else None, "po_qty": str(pl.qty),
               "unit": pl.unit, "invoice_price": str(price) if price is not None else None,
               "po_price": str(pl.unit_price), "tolerance": str(tol), "status": "ok"}
        if price is not None:
            diff = q(price - pl.unit_price)
            row["price_diff"] = str(diff)
            pct = (diff / pl.unit_price * 100) if pl.unit_price else Decimal(0)
            row["price_diff_pct"] = f"{pct:.2f}"
            if diff > tol:
                price_fail.append((il, pl, diff, tol, pct))
                row["status"] = "price"
            elif diff != 0:
                price_note.append((il, pl, diff, tol, pct))
        # quantity
        if il.qty is not None:
            if goods:
                received = po.received.get(pl_no)
                row["received_qty"] = str(received) if received is not None else "0"
                if not received or il.qty > received:
                    qty_fail.append((il, pl, received or Decimal(0), "received"))
                    row["status"] = "qty"
            elif il.qty > pl.qty:
                qty_fail.append((il, pl, pl.qty, "ordered"))
                row["status"] = "qty"
        rows.append(row)

    rules: list[RuleOutcome] = []
    # R-PO-06 lines on PO
    if unmatched:
        names = "; ".join(f"line {il.index} '{il.description}'" for il in unmatched[:3])
        rules.append(fail("R-PO-06", f"{len(unmatched)} invoice line(s) do not match anything on {po.po_number}: "
                                     f"{names}.", "high", unmatched=[il.index for il in unmatched]))
    else:
        rules.append(passed("R-PO-06", f"All {len(inv_lines)} invoice line(s) matched to lines on {po.po_number}.",
                            matched=len(inv_lines)))
    # R-PO-02 price
    if price_fail:
        il, pl, diff, tol, pct = price_fail[0]
        rules.append(fail("R-PO-02", f"Line {il.index} ('{pl.description}'): billed at {inr(pl.unit_price + diff)} "
                                     f"per {pl.unit.rstrip('s')} vs {inr(pl.unit_price)} on the PO — {inr(diff)} "
                                     f"({pct:.2f}%) above, more than the {inr(tol)} tolerance."
                                     + (f" {len(price_fail) - 1} more line(s) above tolerance." if len(price_fail) > 1
                                        else ""), "high",
                          lines=[{"line": x[0].index, "diff": str(x[2]), "tolerance": str(x[3])} for x in price_fail],
                          extra_cost=str(q(sum((x[2] * (x[0].qty or 1) for x in price_fail), Decimal(0))))))
    elif price_note:
        il, pl, diff, tol, pct = price_note[0]
        direction = "above" if diff > 0 else "below"
        rules.append(warn("R-PO-02", f"Line {il.index}: unit price {inr(abs(diff))} {direction} the PO "
                                     f"({abs(pct):.2f}%), within the {inr(tol)} tolerance."
                                     + (f" ({len(price_note) - 1} more small variance(s).)" if len(price_note) > 1
                                        else ""), "low",
                          lines=[{"line": x[0].index, "diff": str(x[2]), "tolerance": str(x[3])} for x in price_note]))
    else:
        rules.append(passed("R-PO-02", "Every unit price equals the PO price."))
    # R-PO-03 quantity
    if qty_fail:
        il, pl, limit, kind = qty_fail[0]
        if kind == "received":
            msg = (f"Line {il.index} ('{pl.description}'): billed {il.qty.normalize():f} {pl.unit} but only "
                   f"{Decimal(limit).normalize():f} received" + (f" ({', '.join(po.grn_ids)})." if po.grn_ids else
                                                                 " — no goods receipt recorded yet."))
        else:
            msg = (f"Line {il.index}: billed {il.qty.normalize():f} {pl.unit} but the PO is for "
                   f"{pl.qty.normalize():f}.")
        rules.append(fail("R-PO-03", msg, "high",
                          lines=[{"line": x[0].index, "billed": str(x[0].qty), "limit": str(x[2]), "kind": x[3]}
                                 for x in qty_fail]))
    elif goods:
        rules.append(passed("R-PO-03", f"Billed quantities are within what was received "
                                       f"({', '.join(po.grn_ids) or 'GRN'}) — three-way match.", grns=po.grn_ids))
    else:
        rules.append(passed("R-PO-03", "Services: billed quantities are within the PO (two-way match)."))
    return rows, rules


# ----------------------------------------------------------------------------------------------- cumulative
def r_po_04_cumulative(inv_total: Decimal | None, po: POData, policy: dict) -> tuple[RuleOutcome, dict]:
    pct_allowed = Decimal(str(policy.get("tolerances", {}).get("po_overbill_pct", 1.0)))
    total = inv_total or Decimal("0.00")
    limit = q(po.total * (1 + pct_allowed / 100))
    after = po.consumed + total
    pct_after = (after / po.total * 100) if po.total else Decimal(0)
    remaining = po.total - po.consumed
    info = {"po_number": po.po_number, "po_total": str(po.total), "consumed_before": str(po.consumed),
            "this_invoice": str(total), "after": str(after), "remaining_before": str(remaining),
            "pct_after": f"{pct_after:.1f}", "allowed_pct": str(pct_allowed), "limit": str(limit)}
    if after > limit:
        overage = q(after - po.total)
        info["overage"] = str(overage)
        info["approvable"] = str(max(remaining, Decimal("0.00")))
        return fail("R-PO-04", f"This invoice bills {inr(total)} but only {inr(max(remaining, Decimal(0)))} remains on "
                               f"{po.po_number} ({inr(po.consumed)} of {inr(po.total)} already billed). Together they "
                               f"come to {pct_after:.0f}% of the PO — {inr(overage)} over.", "high", **info), info
    if after > po.total:
        return warn("R-PO-04", f"After this invoice {po.po_number} is {pct_after:.1f}% billed — over the PO by "
                               f"{inr(after - po.total)}, within the {pct_allowed}% allowance.", "low", **info), info
    return passed("R-PO-04", f"After this invoice {inr(after)} of {inr(po.total)} ({pct_after:.0f}%) of "
                             f"{po.po_number} is billed.", **info), info
