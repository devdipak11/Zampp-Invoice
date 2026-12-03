"""Golden tests: every scenario in MANIFEST.json, run in order after a reset, in cache mode (no API calls)."""
import json

from sqlmodel import select

from app.db import session_scope
from app.models import POConsumption, RunStep

from .conftest import MANIFEST, run_scenario


def test_all_scenarios_in_order(fresh):
    results = {}
    for item in MANIFEST:
        res = run_scenario(item["scenario"])
        run = res["run"]
        results[item["scenario"]] = res
        assert run.status == "completed"
        assert run.decision == item["expected_decision"], (item["file"], run.decision, run.reason_codes)
        assert set(item["expected_reasons"]) <= set(run.reason_codes), (item["file"], run.reason_codes)
        if item["expected_reasons"]:
            assert run.reason_codes[0] == item["expected_reasons"][0], (item["file"], run.reason_codes)
        assert run.summary and len(run.summary) > 30
        assert run.extraction_source in ("cache", "cache_bootstrap")
        if run.decision == "NEEDS_REVIEW":
            assert run.review_question and run.suggested_action
        with session_scope() as s:
            steps = s.exec(select(RunStep).where(RunStep.run_id == run.id)).all()
            assert all(st.status != "pending" and st.status != "running" for st in steps)
            assert len(steps) == 9

    # 01: ERP payload pays the master account and PO-4501 is consumed
    erp = [d for d in results["01"]["drafts"] if d.kind == "erp_payload"]
    assert erp and json.loads(erp[0].body)["payment"]["pay_to"]["account_no"] == "50200048213371"
    # 03 consumed 60%; 04 is held with the exact overage and a partial-approval amount
    r04 = results["04"]["run"]
    assert "₹1,70,240.00" in r04.review_question and "₹2,34,080.00" in r04.review_question
    ev = results["04"]["rules"]["R-PO-04"].evidence
    assert ev["overage"] == "63840.00" and ev["approvable"] == "170240.00" and ev["pct_after"] == "115.0"
    # 05 suggests PO-4533
    assert results["05"]["run"].suggested_po == "PO-4533"
    assert results["05"]["run"].doc_kind == "scanned"
    # 06 links to run #1
    assert results["06"]["rules"]["R-DUP-02"].evidence["original_run"] == results["01"]["run"].id
    # 07: critical, verification email to the ON-FILE contact, never the invoice address
    r07 = results["07"]
    assert r07["run"].severity == "critical"
    mail = next(d for d in r07["drafts"] if d.purpose == "bank_verification")
    assert mail.to == "accounts@orionelectricals.example"
    assert "mailbox.example" not in mail.to
    # 08: email lists the two missing fields
    mail = next(d for d in results["08"]["drafts"] if d.purpose == "needs_info")
    assert "Invoice number" in mail.body and "Invoice date" in mail.body
    # 12: approved with a note about the variance
    assert "₹0.40" in results["12"]["run"].summary
    # consumption written only for approvals
    with session_scope() as s:
        cons = {c.run_id for c in s.exec(select(POConsumption)).all()}
    approved = {results[k]["run"].id for k in results if results[k]["run"].decision == "AUTO_APPROVED"}
    assert cons == approved


def test_scenario_order_dependence(fresh):
    """04 alone (without 03 first) stays within the PO; 06 alone is not a duplicate."""
    assert run_scenario("04")["run"].decision == "AUTO_APPROVED"
    assert run_scenario("06")["run"].decision != "REJECTED"


def test_rerunning_same_file_is_rejected_as_duplicate(fresh):
    first = run_scenario("02")["run"]
    again = run_scenario("02")
    assert again["run"].decision == "REJECTED"
    assert again["rules"]["R-DUP-01"].evidence["original_run"] == first.id
