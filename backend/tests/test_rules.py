"""Unit tests for every rule family, including boundaries (exactly at tolerance, just over, etc.)."""
from datetime import date
from decimal import Decimal

import pytest

from app.config import load_default_policy
from app.pipeline.decide import decide
from app.pipeline.types import NLine, NormalizedInvoice, fail, passed, warn
from app.rules import validation_rules as V
from app.rules.duplicate_rules import PriorInvoice, check_duplicates
from app.rules.po_rules import POData, POLineData, match_lines, pick_suggestion, price_tolerance, \
    r_po_04_cumulative, score_candidates

P = load_default_policy()
Dc = Decimal


def inv(**kw) -> NormalizedInvoice:
    base = dict(document_type="tax_invoice", vendor_name="Shree Ganesh Packaging Pvt Ltd",
                vendor_gstin="27AAKCS4821K1Z0", vendor_email="", bill_to_name="Acme Foods Pvt Ltd",
                bill_to_gstin="06AAJCA3412K1ZU", invoice_number="SGP/1", invoice_number_norm="SGP1",
                invoice_date=date(2026, 11, 8), invoice_date_raw="2026-11-08", due_date=None, po_reference="PO-1",
                lines=[NLine(1, "Box", "4819", Dc("10"), "nos", Dc("100.00"), Dc("1000.00"), Dc("18"))],
                subtotal=Dc("1000.00"), cgst=Dc("0"), sgst=Dc("0"), igst=Dc("180.00"), tax_total=Dc("180.00"),
                total=Dc("1180.00"), bank_account_no="", bank_ifsc="", notes="",
                confidence={"vendor_name": 1, "invoice_number": 1, "invoice_date": 1, "total": 1})
    base.update(kw)
    return NormalizedInvoice(**base)


# ----------------------------------------------------------------------------------------------- extraction
def test_required_fields_missing_lists_exactly_what_is_missing():
    r = V.r_ext_01_required(inv(invoice_number="", invoice_date_raw="", invoice_date=None), P)
    assert r.outcome == "fail"
    assert r.evidence["missing"] == ["invoice_number", "invoice_date"]
    assert "invoice number and invoice date" in r.message


def test_required_fields_present():
    assert V.r_ext_01_required(inv(), P).outcome == "pass"


@pytest.mark.parametrize("conf,outcome", [(0.80, "pass"), (0.79, "warn"), (0.95, "pass")])
def test_confidence_threshold_boundary(conf, outcome):
    i = inv(confidence={"vendor_name": 1, "invoice_number": conf, "invoice_date": 1, "total": 1})
    assert V.r_ext_02_confidence(i, P).outcome == outcome


# ----------------------------------------------------------------------------------------------- arithmetic
@pytest.mark.parametrize("printed,outcome", [("1000.00", "pass"), ("1001.00", "pass"), ("1001.01", "warn"),
                                             ("1005.00", "warn"), ("1005.01", "fail")])
def test_line_maths_bands(printed, outcome):
    i = inv(lines=[NLine(1, "Box", "", Dc("10"), "nos", Dc("100.00"), Dc(printed), Dc("18"))])
    assert V.r_val_01_line_maths(i, P).outcome == outcome


def test_lines_sum_vs_subtotal():
    assert V.r_val_02_lines_sum(inv(subtotal=Dc("1000.00")), P).outcome == "pass"
    assert V.r_val_02_lines_sum(inv(subtotal=Dc("1003.00")), P).outcome == "warn"
    assert V.r_val_02_lines_sum(inv(subtotal=Dc("1100.00")), P).outcome == "fail"


def test_total_misread_fails():
    # a misread total (1,180 read as 1,780) fails Σ + tax = total
    r = V.r_val_03_total(inv(total=Dc("1780.00")), P)
    assert r.outcome == "fail" and "1,180.00" in r.message


def test_total_rounding_at_one_rupee_passes():
    assert V.r_val_03_total(inv(total=Dc("1181.00")), P).outcome == "pass"
    assert V.r_val_03_total(inv(total=Dc("1181.01")), P).outcome == "warn"


def test_dates():
    today = date(2026, 12, 3)
    assert V.r_val_04_dates(inv(), today).outcome == "pass"
    assert V.r_val_04_dates(inv(invoice_date=date(2026, 12, 4)), today).outcome == "fail"
    assert V.r_val_04_dates(inv(invoice_date=None, invoice_date_raw="31/31/2026"), today).outcome == "fail"
    assert V.r_val_04_dates(inv(due_date=date(2026, 11, 1)), today).outcome == "warn"


def test_bill_to():
    assert V.r_val_05_bill_to(inv(), "06AAJCA3412K1ZU", "Acme").outcome == "pass"
    assert V.r_val_05_bill_to(inv(bill_to_gstin="07AAACP0165G2ZQ"), "06AAJCA3412K1ZU", "Acme").outcome == "fail"
    assert V.r_val_05_bill_to(inv(bill_to_gstin=""), "06AAJCA3412K1ZU", "Acme").outcome == "warn"


# ----------------------------------------------------------------------------------------------- GST
def test_gstin_rule():
    assert V.r_gst_01_valid(inv()).outcome == "pass"
    assert V.r_gst_01_valid(inv(vendor_gstin="27AAKCS4821K1Z1")).outcome == "fail"
    assert V.r_gst_01_valid(inv(vendor_gstin="")).outcome == "fail"


def test_tax_type_inter_state_igst_ok():
    assert V.r_gst_02_tax_type(inv(), "06", "27", P).outcome == "pass"


def test_tax_type_intra_state_igst_fails():
    r = V.r_gst_02_tax_type(inv(), "06", "06", P)
    assert r.outcome == "fail" and r.evidence["expected"] == "CGST+SGST"


def test_tax_type_inter_state_cgst_fails():
    i = inv(cgst=Dc("90"), sgst=Dc("90"), igst=Dc("0"))
    assert V.r_gst_02_tax_type(i, "06", "27", P).outcome == "fail"


def test_tax_type_intra_unequal_split_fails():
    i = inv(cgst=Dc("100"), sgst=Dc("80"), igst=Dc("0"))
    assert V.r_gst_02_tax_type(i, "06", "06", P).outcome == "fail"
    assert V.r_gst_02_tax_type(inv(cgst=Dc("90"), sgst=Dc("90"), igst=Dc("0")), "06", "06", P).outcome == "pass"


@pytest.mark.parametrize("tax,outcome", [("180.00", "pass"), ("181.00", "pass"), ("184.00", "warn"),
                                         ("200.00", "fail")])
def test_tax_amount(tax, outcome):
    i = inv(igst=Dc(tax), tax_total=Dc(tax), total=Dc("1000") + Dc(tax))
    assert V.r_gst_03_tax_amount(i, P).outcome == outcome


# ----------------------------------------------------------------------------------------------- PO
def po(**kw) -> POData:
    base = dict(po_number="PO-1", vendor_id="V1", title="Boxes", issue_date=date(2026, 10, 1),
                subtotal=Dc("1000.00"), total=Dc("1180.00"), status="open", category="goods",
                lines=[POLineData(1, "Box", "SKU", Dc("10"), "nos", Dc("100.00"), Dc("18"))],
                received={1: Dc("10")}, grn_ids=["GRN-1"], consumed=Dc("0"))
    base.update(kw)
    return POData(**base)


def test_price_tolerance_is_lower_of_pct_and_abs():
    assert price_tolerance(Dc("100.00"), P) == Dc("2.00")
    assert price_tolerance(Dc("50000.00"), P) == Dc("500.00")  # 2% = 1000, capped at 500


# PO price 100.00 -> tolerance 2.00. Billing below the PO price never blocks payment (it is a note).
@pytest.mark.parametrize("price,outcome", [("100.00", "pass"), ("102.00", "warn"), ("102.01", "fail"),
                                           ("97.00", "warn"), ("99.00", "warn")])
def test_unit_price_boundaries(price, outcome):
    lines = [NLine(1, "Box", "", Dc("10"), "nos", Dc(price), Dc(price) * 10, Dc("18"))]
    rows, rules = match_lines(lines, po(), P, None)
    assert next(x for x in rules if x.rule_id == "R-PO-02").outcome == outcome


def test_qty_more_than_received_fails_three_way():
    lines = [NLine(1, "Box", "", Dc("11"), "nos", Dc("100.00"), Dc("1100.00"), Dc("18"))]
    _, rules = match_lines(lines, po(), P, None)
    assert next(x for x in rules if x.rule_id == "R-PO-03").outcome == "fail"


def test_qty_equal_received_passes():
    lines = [NLine(1, "Box", "", Dc("10"), "nos", Dc("100.00"), Dc("1000.00"), Dc("18"))]
    _, rules = match_lines(lines, po(), P, None)
    assert next(x for x in rules if x.rule_id == "R-PO-03").outcome == "pass"


def test_partial_grn_blocks_unreceived_quantity():
    lines = [NLine(1, "Box", "", Dc("10"), "nos", Dc("100.00"), Dc("1000.00"), Dc("18"))]
    _, rules = match_lines(lines, po(received={1: Dc("8")}), P, None)
    r = next(x for x in rules if x.rule_id == "R-PO-03")
    assert r.outcome == "fail" and "8" in r.message


def test_services_two_way_uses_po_qty():
    lines = [NLine(1, "Box", "", Dc("10"), "nos", Dc("100.00"), Dc("1000.00"), Dc("18"))]
    _, rules = match_lines(lines, po(category="services", received={}), P, None)
    assert next(x for x in rules if x.rule_id == "R-PO-03").outcome == "pass"


def test_unmatched_line():
    lines = [NLine(1, "Diesel generator rental", "", Dc("1"), "nos", Dc("100.00"), Dc("100.00"), Dc("18"))]
    _, rules = match_lines(lines + [NLine(2, "Box", "", Dc("1"), "nos", Dc("100"), Dc("100"), Dc("18"))], po(), P,
                           None)
    assert next(x for x in rules if x.rule_id == "R-PO-06").outcome == "fail"


def test_cumulative_boundaries():
    p = po(total=Dc("1000.00"), consumed=Dc("600.00"))
    # allowance 1% -> limit 1010.00
    assert r_po_04_cumulative(Dc("400.00"), p, P)[0].outcome == "pass"
    assert r_po_04_cumulative(Dc("410.00"), p, P)[0].outcome == "warn"  # exactly at the limit
    r, info = r_po_04_cumulative(Dc("411.00"), p, P)  # Rs 1 over the limit
    assert r.outcome == "fail"
    assert info["approvable"] == "400.00" and info["overage"] == "11.00"


def test_po_inference_requires_score_and_margin():
    i = inv()
    a = po(po_number="PO-A", title="Boxes", total=Dc("1180.00"))
    b = po(po_number="PO-B", title="Chairs", total=Dc("90000.00"),
           lines=[POLineData(1, "Office chair", "", Dc("10"), "nos", Dc("9000"), Dc("18"))])
    cands = score_candidates(i.total, i.invoice_date, i.lines, [a, b], P)
    assert cands[0]["po_number"] == "PO-A"
    assert pick_suggestion(cands, P)["po_number"] == "PO-A"
    # two near-identical candidates: no suggestion (margin < 0.15)
    a2 = po(po_number="PO-A2", title="Boxes", total=Dc("1180.00"))
    assert pick_suggestion(score_candidates(i.total, i.invoice_date, i.lines, [a, a2], P), P) is None


def test_po_inference_penalises_po_issued_after_invoice():
    i = inv()
    late = po(issue_date=date(2026, 12, 1))
    c = score_candidates(i.total, i.invoice_date, i.lines, [late], P)[0]
    assert c["components"]["date"] == 0.0


# ----------------------------------------------------------------------------------------------- duplicates
def prior(**kw):
    base = dict(run_id=1, vendor_id="V1", invoice_number="SGP/26-27/0142", number_norm="SGP26270142",
                total=Dc("1180.00"), invoice_date=date(2026, 11, 8), file_hash="aaa", file_name="a.pdf",
                decision="AUTO_APPROVED")
    base.update(kw)
    return PriorInvoice(**base)


def dup(**kw):
    base = dict(file_hash="bbb", vendor_id="V1", number="SGP-26-27-142", number_norm="SGP2627142",
                total=Dc("1180.00"), invoice_date=date(2026, 11, 8), prior=[prior()], policy=P)
    base.update(kw)
    return check_duplicates(**base)


def test_dup_exact_hash():
    assert dup(file_hash="aaa").rule.rule_id == "R-DUP-01"


def test_dup_exact_number():
    r = dup(number="SGP/26-27/0142", number_norm="SGP26270142").rule
    assert r.rule_id == "R-DUP-03" and r.outcome == "fail"


def test_dup_fuzzy_all_signals():
    res = dup()
    assert res.rule.rule_id == "R-DUP-02" and res.duplicate_of == 1


def test_dup_fuzzy_needs_amount():
    assert dup(total=Dc("1181.01")).rule.outcome == "pass"
    assert dup(total=Dc("1181.00")).rule.rule_id == "R-DUP-02"  # within Rs 1


@pytest.mark.parametrize("days,rule", [(30, "R-DUP-02"), (31, "pass")])
def test_dup_window_boundary(days, rule):
    from datetime import timedelta
    r = dup(invoice_date=date(2026, 11, 8) + timedelta(days=days)).rule
    assert (r.rule_id if r.outcome != "pass" else "pass") == rule


def test_possible_duplicate_is_held_not_rejected():
    r = dup(number="ZX-991", number_norm="ZX991").rule
    assert r.rule_id == "R-DUP-04" and r.outcome == "warn"
    assert decide([r]).decision == "NEEDS_REVIEW"


def test_other_vendor_never_duplicate():
    assert dup(vendor_id="V2").rule.outcome == "pass"


# ----------------------------------------------------------------------------------------------- decide
def test_precedence_reject_beats_everything():
    d = decide([fail("R-VEN-03", "bank", "critical"), fail("R-DUP-02", "dup", "critical"),
                fail("R-EXT-01", "missing"),
                fail("R-PO-04", "over")])
    assert d.decision == "REJECTED"
    assert d.reason_codes[0] == "R-DUP-02" and set(d.reason_codes) == {"R-DUP-02", "R-VEN-03", "R-EXT-01", "R-PO-04"}


def test_precedence_critical_beats_needs_info():
    d = decide([fail("R-EXT-01", "missing", labels=["invoice number"]), fail("R-VEN-03", "bank", "critical")])
    assert d.decision == "NEEDS_REVIEW" and d.severity == "critical"


def test_precedence_info_beats_review():
    d = decide([fail("R-PO-04", "over"), fail("R-EXT-01", "missing", labels=["invoice date"])])
    assert d.decision == "NEEDS_INFO"
    assert "invoice date" in d.suggested_action


def test_warnings_are_notes_on_approval():
    d = decide([passed("R-VAL-01", "ok"), warn("R-PO-02", "40 paise above", "low")])
    assert d.decision == "AUTO_APPROVED" and d.notes == ["40 paise above"]


@pytest.mark.parametrize("rule", ["R-EXT-02", "R-PO-05", "R-DUP-04", "R-APR-01"])
def test_review_warnings_need_a_human(rule):
    ev = {"suggested": {"po_number": "PO-1", "title": "x", "score": 0.9}} if rule == "R-PO-05" else {}
    d = decide([warn(rule, "check", "high", **ev)])
    assert d.decision == "NEEDS_REVIEW"


@pytest.mark.parametrize("rule", ["R-VAL-01", "R-VAL-03", "R-GST-02", "R-PO-01", "R-PO-02", "R-PO-03", "R-PO-04",
                                  "R-PO-06", "R-SYS-01", "R-DOC-00", "R-VEN-04", "R-VEN-03", "R-GST-04",
                                  "R-VEN-01"])
def test_every_review_has_question_and_action(rule):
    d = decide([fail(rule, "Something is off.", "high")])
    assert d.decision == "NEEDS_REVIEW"
    assert d.review_question and d.suggested_action


def test_decide_is_pure_and_deterministic():
    rules = [fail("R-PO-04", "over", this_invoice="10", remaining_before="5", po_number="PO-1", approvable="5",
                  overage="5"), warn("R-PO-02", "note")]
    assert decide(rules).as_dict() == decide(list(rules)).as_dict()
