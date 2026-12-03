"""Stage 8 — Decide. A pure function of rule results (plus a few invoice facts for wording).

Precedence (see docs/PROCESS_MAP.md) — first match wins, every reason is listed:
  1 REJECTED        confirmed duplicate · blocked vendor · not a tax invoice
  2 NEEDS_REVIEW    critical risk: bank details changed · GSTIN differs from master · unknown vendor
  3 NEEDS_INFO      a critical field is absent
  4 NEEDS_REVIEW    any other failing rule, plus warnings that need a human
  5 AUTO_APPROVED   everything else; remaining warnings become notes
The LLM is never consulted here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal

from ..money import inr
from ..rules.catalog import short
from .types import RuleOutcome, passed, warn

REJECT_ON_FAIL = {"R-DUP-01", "R-DUP-02", "R-DUP-03", "R-VEN-02", "R-DOC-01"}
CRITICAL_ON_FAIL = {"R-VEN-03", "R-GST-04", "R-VEN-01"}
INFO_ON_FAIL = {"R-EXT-01"}
# Warnings that still need a human (others are notes on an approval).
REVIEW_ON_WARN = {"R-EXT-02", "R-PO-05", "R-DUP-04", "R-APR-01"}

SEVERITY_ORDER = {"critical": 0, "high": 1, "low": 2, "info": 3}


@dataclass
class Decision:
    decision: str
    tier: int
    severity: str | None  # critical | high | normal — review-queue ordering
    reason_codes: list[str]
    review_question: str | None = None
    suggested_action: str | None = None
    suggested_po: str | None = None
    notes: list[str] = field(default_factory=list)
    approvable_amount: str | None = None

    def as_dict(self) -> dict:
        return dict(self.__dict__)


def approval_ceiling_rule(total: Decimal | None, policy: dict) -> RuleOutcome | None:
    ceiling = Decimal(str(policy.get("approval", {}).get("auto_approve_ceiling_inr", 500000)))
    if total is None:
        return None
    if total > ceiling:
        return warn("R-APR-01", f"Total {inr(total)} is above the auto-approval limit of {inr(ceiling)}; a person "
                                f"must approve it.", "high", total=str(total), ceiling=str(ceiling))
    return passed("R-APR-01", f"Total {inr(total)} is within the auto-approval limit of {inr(ceiling)}.",
                  total=str(total), ceiling=str(ceiling))


def _sorted(rs: list[RuleOutcome]) -> list[RuleOutcome]:
    return sorted(rs, key=lambda r: SEVERITY_ORDER.get(r.severity, 9))


def decide(rules: list[RuleOutcome], facts: dict | None = None) -> Decision:
    facts = facts or {}
    fails = [r for r in rules if r.outcome == "fail"]
    warns = [r for r in rules if r.outcome == "warn"]

    reject = _sorted([r for r in fails if r.rule_id in REJECT_ON_FAIL])
    critical = _sorted([r for r in fails if r.rule_id in CRITICAL_ON_FAIL])
    info = [r for r in fails if r.rule_id in INFO_ON_FAIL]
    review = _sorted([r for r in fails if r.rule_id not in REJECT_ON_FAIL | CRITICAL_ON_FAIL | INFO_ON_FAIL]
                     + [r for r in warns if r.rule_id in REVIEW_ON_WARN and r.severity in ("high", "critical")])
    notes = [r.message for r in warns if r not in review]

    ordered = reject + critical + info + review
    codes = list(dict.fromkeys(r.rule_id for r in ordered))

    if reject:
        d = Decision("REJECTED", 1, None, codes, notes=notes)
        d.suggested_action = _reject_action(reject[0])
        return d
    if critical:
        d = Decision("NEEDS_REVIEW", 2, "critical", codes, notes=notes)
        d.review_question, d.suggested_action = _question(critical[0], facts)
        return d
    if info:
        d = Decision("NEEDS_INFO", 3, "normal", codes, notes=notes)
        labels = info[0].evidence.get("labels", [])
        d.suggested_action = f"Email the vendor's contact on file asking for the {_join(labels)}."
        return d
    if review:
        severity = "high" if any(r.severity in ("high", "critical") for r in review) else "normal"
        d = Decision("NEEDS_REVIEW", 4, severity, codes, notes=notes)
        d.review_question, d.suggested_action = _question(review[0], facts)
        if review[0].rule_id == "R-PO-05":
            d.suggested_po = (review[0].evidence.get("suggested") or {}).get("po_number")
        if review[0].rule_id == "R-PO-04":
            d.approvable_amount = review[0].evidence.get("approvable")
        if len(review) > 1:
            d.review_question += f" (Also check: {', '.join(short(r.rule_id).lower() for r in review[1:4])}.)"
        return d
    return Decision("AUTO_APPROVED", 5, None, [], notes=notes)


def _reject_action(r: RuleOutcome) -> str:
    rid = r.rule_id
    if rid in ("R-DUP-01", "R-DUP-02", "R-DUP-03"):
        return f"Do not pay. Link to run #{r.evidence.get('original_run')}, which is the original; tell the vendor it " \
               f"is already being processed."
    if rid == "R-VEN-02":
        return "Do not pay. Send the vendor a notice that their account is on hold, and route any query to procurement."
    if rid == "R-DOC-01":
        dt = r.evidence.get("document_type")
        if dt == "proforma":
            return "Do not book. Ask the vendor to send the tax invoice once goods are dispatched."
        return "Do not book. Ask the sender for a tax invoice if a payment is due."
    return "Do not pay."


def _question(r: RuleOutcome, f: dict) -> tuple[str, str]:
    ev = r.evidence
    rid = r.rule_id
    vendor = f.get("vendor_name") or "the vendor"
    total = f.get("total")
    total_s = inr(total) if total is not None else "the amount"
    if rid == "R-VEN-03":
        return (f"{vendor} is asking to be paid into a different bank account ({ev.get('invoice_account')}, IFSC "
                f"{ev.get('invoice_ifsc')}) than the one on file ({ev.get('master_account')}). Has the change been "
                f"verified by phone with the contact on file?",
                f"Keep the payment blocked. Call {ev.get('contact_name') or 'the contact on file'} on "
                f"{ev.get('contact_phone') or 'the number on file'} (not a number from the invoice), and send the "
                f"verification email to the on-file address. Approve only after the bank change is confirmed and "
                f"updated in the vendor master.")
    if rid == "R-GST-04":
        return (f"The GSTIN on this invoice ({ev.get('invoice_gstin')}) is not {vendor}'s GSTIN on file "
                f"({ev.get('master_gstin')}). Is this really from {vendor}?",
                "Hold. Confirm with the vendor's contact on file; if the GSTIN is wrong, ask for a corrected invoice; "
                "if it isn't theirs, report it as attempted fraud.")
    if rid == "R-VEN-01":
        return (f"'{ev.get('name') or 'This supplier'}' is not in the vendor master. Is this a supplier you buy from?",
                "Reject, or send the supplier to procurement for onboarding (KYC, GST and bank verification) and "
                "re-run the invoice afterwards.")
    if rid == "R-PO-04":
        return (f"Invoice bills {inr(ev.get('this_invoice'))} but only {inr(ev.get('remaining_before'))} remains on "
                f"{ev.get('po_number')}. Approve the full amount, approve {inr(ev.get('approvable'))} only, or reject?",
                f"Approve {inr(ev.get('approvable'))} (the PO balance) and ask the vendor for a credit note of "
                f"{inr(ev.get('overage'))} — or ask procurement to amend the PO if the extra work was agreed.")
    if rid == "R-PO-05":
        s = ev.get("suggested") or {}
        return (f"No PO was quoted. Is this invoice for {s.get('po_number')} ({s.get('title')})? "
                f"Match score {s.get('score', 0):.2f}.",
                f"Confirm {s.get('po_number')} — the amount equals its balance and the PO was issued before the "
                f"invoice. Then approve.")
    if rid == "R-PO-01":
        cands = ev.get("candidates") or []
        if ev.get("suggested"):
            return (f"The invoice quotes {ev.get('quoted')}, which doesn't exist. Is it {ev.get('suggested')}?",
                    f"Confirm {ev.get('suggested')} if it is the right order, otherwise ask the vendor for the correct PO.")
        if cands:
            return (f"No PO was quoted and none of {vendor}'s open POs is a clear match. Which PO does this invoice "
                    f"belong to?", f"Pick the PO from the candidates ({', '.join(c['po_number'] for c in cands[:3])}) "
                                   f"or ask the requester; reject if there was no order.")
        return (f"There is no usable purchase order for this invoice. Should {total_s} be paid without a PO?",
                "Ask the requester to raise a PO (or confirm the order) before approving.")
    if rid == "R-PO-02":
        return (f"{r.message} Accept the higher price?",
                f"Reject the variance and ask for a revised invoice at the PO price, or approve if procurement agreed "
                f"the new price (extra cost {inr(ev.get('extra_cost'))}).")
    if rid == "R-PO-03":
        return (f"{r.message} Pay for more than was received?",
                "Approve only the received quantity: ask the vendor to re-invoice, or wait for the goods receipt.")
    if rid == "R-PO-06":
        return (f"{r.message} Were these items ordered?",
                "Check with the requester; approve only if the items were ordered outside the PO and a PO amendment "
                "is raised.")
    if rid == "R-DUP-04":
        return (f"{r.message} Is this a separate order?",
                f"Compare with run #{ev.get('original_run')}. Approve if it is a genuine repeat order; reject as a "
                f"duplicate otherwise.")
    if rid == "R-EXT-02":
        fields = ", ".join(f"{x['label']} ({x['confidence']:.0%})" for x in ev.get("fields", []))
        return (f"Some key fields were hard to read: {fields}. Do the highlighted values match the document?",
                "Check the highlighted fields against the PDF; approve if they are right, otherwise correct and "
                "re-run or request a clearer copy.")
    if rid == "R-APR-01":
        return (f"{total_s} is above the auto-approval limit. All other checks passed. Approve?",
                "Approve if the spend is expected; the PO, receipt and prices all match.")
    if rid == "R-GST-02":
        return (f"{r.message} Ask for a corrected invoice?",
                f"Request a revised invoice with the right tax head — GST charged under the wrong head cannot be "
                f"claimed as input credit. Do not pay {total_s} as billed.")
    if rid in ("R-GST-01", "R-GST-03", "R-VAL-01", "R-VAL-02", "R-VAL-03", "R-VAL-05", "R-VAL-04"):
        return (f"{r.message} Is the invoice right as printed?",
                "Check the figures on the PDF. If it was read correctly, ask the vendor for a corrected invoice; if "
                "it was misread, correct and approve.")
    if rid == "R-SYS-01":
        return ("The system could not finish its checks on this invoice. Re-run it, or review it by hand?",
                f"Re-run the invoice in a minute. ({r.message})")
    if rid == "R-DOC-00":
        return (f"{r.message} Get a readable copy?", "Ask the sender for a readable, unlocked PDF and upload it again.")
    if rid == "R-VEN-04":
        return (f"{r.message} Pay before onboarding is complete?",
                "Hold until procurement completes onboarding, then re-run.")
    return (f"{r.message} Approve, reject or request information?", "Review the evidence and decide.")


def _join(items: list[str]) -> str:
    if len(items) <= 1:
        return "".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
