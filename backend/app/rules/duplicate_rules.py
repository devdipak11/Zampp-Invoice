"""Pure duplicate-detection rules for stage 6.

R-DUP-01  exact file hash                       -> confirmed  (REJECTED)
R-DUP-03  same vendor + same normalised number   -> confirmed  (REJECTED)
R-DUP-02  same vendor + total within Rs 1 + date within window + number similarity >= threshold
                                                 -> confirmed  (REJECTED; every signal agrees)
R-DUP-04  same vendor + total within Rs 1 + date within window, number not similar
                                                 -> possible   (NEEDS_REVIEW; a human decides)
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from rapidfuzz import fuzz

from ..money import inr
from ..pipeline.types import RuleOutcome, fail, passed, warn


@dataclass
class PriorInvoice:
    run_id: int
    vendor_id: str | None
    invoice_number: str | None
    number_norm: str | None
    total: Decimal | None
    invoice_date: date | None
    file_hash: str
    file_name: str
    decision: str | None


@dataclass
class DupResult:
    rule: RuleOutcome
    duplicate_of: int | None = None
    candidates: list[dict] | None = None


def similarity(a: str, b: str) -> float:
    return float(fuzz.ratio(a or "", b or ""))


def check_duplicates(*, file_hash: str, vendor_id: str | None, number: str, number_norm: str, total: Decimal | None,
                     invoice_date: date | None, prior: list[PriorInvoice], policy: dict) -> DupResult:
    window = int(policy.get("duplicates", {}).get("window_days", 30))
    threshold = float(policy.get("duplicates", {}).get("invoice_no_similarity", 85))
    tol = Decimal("1.00")

    for p in prior:
        if p.file_hash and p.file_hash == file_hash:
            return DupResult(fail("R-DUP-01", f"This exact file was already processed in run #{p.run_id} "
                                              f"({p.file_name}).", "critical", original_run=p.run_id,
                                  original_file=p.file_name, signals=["identical file fingerprint"]), p.run_id)

    same_vendor = [p for p in prior if vendor_id and p.vendor_id == vendor_id]
    if number_norm:
        for p in same_vendor:
            if p.number_norm and p.number_norm == number_norm:
                return DupResult(fail("R-DUP-03", f"Invoice number {number} from this vendor was already processed "
                                                  f"in run #{p.run_id} (printed there as {p.invoice_number}).",
                                      "critical", original_run=p.run_id, original_number=p.invoice_number,
                                      signals=["same vendor", "same invoice number"]), p.run_id)

    candidates = []
    for p in same_vendor:
        if total is None or p.total is None:
            continue
        amount_ok = abs(total - p.total) <= tol
        days = abs((invoice_date - p.invoice_date).days) if invoice_date and p.invoice_date else None
        date_ok = days is not None and days <= window
        sim = similarity(number_norm, p.number_norm or "") if number_norm else 0.0
        candidates.append({"run_id": p.run_id, "invoice_number": p.invoice_number, "total": str(p.total),
                           "days_apart": days, "number_similarity": round(sim, 1), "amount_match": amount_ok})
        if amount_ok and date_ok and sim >= threshold:
            signals = ["same vendor", f"same total ({inr(total)})", ("same invoice date" if days == 0 else f"dates {days} day(s) apart"),
                       f"invoice numbers {sim:.0f}% similar ({p.invoice_number} vs {number})"]
            when = "the same date" if days == 0 else f"dates {days} day(s) apart"
            return DupResult(fail("R-DUP-02", f"Same vendor, same amount ({inr(total)}), {when}, and "
                                              f"invoice number {number} is {sim:.0f}% similar to {p.invoice_number} "
                                              f"from run #{p.run_id}. This is a resent copy.", "critical",
                                  original_run=p.run_id, original_number=p.invoice_number, similarity=round(sim, 1),
                                  days_apart=days, signals=signals, threshold=threshold), p.run_id, candidates)
        if amount_ok and date_ok:
            return DupResult(warn("R-DUP-04", f"Run #{p.run_id} from the same vendor has the same amount "
                                              f"({inr(total)}) and is {days} day(s) apart, but a different invoice "
                                              f"number ({p.invoice_number}). Could be a repeat order or a duplicate.",
                                  "high", original_run=p.run_id, original_number=p.invoice_number,
                                  similarity=round(sim, 1), days_apart=days), None, candidates)
    n = len(prior)
    return DupResult(passed("R-DUP-01", f"No earlier invoice matches (checked {n} earlier invoice"
                                        f"{'s' if n != 1 else ''}, {len(same_vendor)} from this vendor).",
                            checked=n, same_vendor=len(same_vendor), candidates=candidates[:5]), None, candidates)
