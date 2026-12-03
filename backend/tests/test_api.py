"""API tests through the real app (worker, SSE, review, stats reconciliation, reference data, policy)."""
import time
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app

from .conftest import MANIFEST


@pytest.fixture
def client(fresh):
    with TestClient(app) as c:
        yield c


def wait(client, run_id, timeout=30):
    t = time.time()
    while time.time() - t < timeout:
        r = client.get(f"/api/runs/{run_id}").json()
        if r["status"] in ("completed", "failed"):
            return r
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def run_all(client):
    ids = [r["run_id"] for r in client.post("/api/demo/run-all").json()["runs"]]
    return [wait(client, i) for i in ids]


def test_health(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["db"] == "ok"


def test_stats_reconcile_with_runs_table(client):
    runs = run_all(client)
    st = client.get("/api/stats").json()
    table = client.get("/api/runs?page_size=200").json()["items"]
    assert st["processed"] == len(table) == len(MANIFEST)
    assert st["auto_approved"] == sum(1 for r in table if r["decision"] == "AUTO_APPROVED") == 4
    assert st["in_review"] == sum(1 for r in table if r["final_decision"] == "NEEDS_REVIEW") == 4
    assert st["awaiting_vendor"] == 1 and st["rejected"] == 3
    assert Decimal(st["value_processed"]) == sum(Decimal(r["total"]) for r in table if r["total"])
    assert Decimal(st["value_held"]) == sum(Decimal(r["total"]) for r in table
                                            if r["final_decision"] in ("NEEDS_REVIEW", "NEEDS_INFO"))
    assert st["auto_approval_rate"] == round(4 / 12, 4)
    assert sum(st["decision_counts"].values()) == 12
    assert sum(x["count"] for x in st["top_hold_reasons"]) == 8  # one deciding reason per non-approved run
    assert st["decisions_by_day"][0]["AUTO_APPROVED"] == 4
    assert {r["id"] for r in runs} == {r["id"] for r in table}


def test_review_partial_approval_updates_po_balance(client):
    run_all(client)
    q = client.get("/api/review-queue").json()
    assert q["items"][0]["severity"] == "critical"  # bank change first
    r04 = next(i for i in q["items"] if i["scenario"] == "04")
    body = {"action": "approve", "note": "Approve PO balance only", "reviewer_name": "Reviewer",
            "approved_amount": "170240.00"}
    res = client.post(f"/api/runs/{r04['id']}/review", json=body)
    assert res.status_code == 200 and res.json()["final_decision"] == "APPROVED"
    assert res.json()["decision"] == "NEEDS_REVIEW"  # machine decision kept
    po = next(p for p in client.get("/api/masters/pos").json()["items"] if p["po_number"] == "PO-4520")
    assert po["consumed"] == "425600.00" and po["remaining"] == "0.00"
    detail = client.get(f"/api/runs/{r04['id']}").json()
    assert detail["reviews"][0]["approved_amount"] == "170240.00"
    erp = [d for d in detail["drafts"] if d["kind"] == "erp_payload"]
    assert erp and '"withheld": "63840.00"' in erp[0]["body"]
    # cannot decide twice
    assert client.post(f"/api/runs/{r04['id']}/review", json=body).status_code == 409


def test_confirm_suggested_po(client):
    run_all(client)
    r05 = next(i for i in client.get("/api/review-queue").json()["items"] if i["scenario"] == "05")
    res = client.post(f"/api/runs/{r05['id']}/review",
                      json={"action": "confirm_po", "note": "Requester confirmed", "reviewer_name": "R"})
    assert res.status_code == 200
    po = next(p for p in client.get("/api/masters/pos").json()["items"] if p["po_number"] == "PO-4533")
    assert po["consumed"] == "29323.00"
    assert client.get(f"/api/runs/{r05['id']}").json()["invoice"]["po_inferred"] is False


def test_review_validation(client):
    run_all(client)
    rid = next(i for i in client.get("/api/review-queue").json()["items"] if i["scenario"] == "09")["id"]
    assert client.post(f"/api/runs/{rid}/review", json={"action": "approve", "note": " ", "reviewer_name": "R"}
                       ).status_code == 422
    assert client.post(f"/api/runs/{rid}/review", json={"action": "approve", "note": "ok", "reviewer_name": "R",
                                                         "approved_amount": "99999999"}).status_code == 422
    res = client.post(f"/api/runs/{rid}/review", json={"action": "request_info", "note": "Please re-issue with "
                                                       "CGST + SGST.", "reviewer_name": "R"})
    assert res.json()["final_decision"] == "NEEDS_INFO"
    d = client.get(f"/api/runs/{rid}").json()
    assert any(x["purpose"] == "needs_info" and x["to"] == "finance@aravalihygiene.example" for x in d["drafts"])


def test_reject_and_queue_shrinks(client):
    run_all(client)
    before = client.get("/api/review-queue").json()["counts"]["review"]
    rid = next(i for i in client.get("/api/review-queue").json()["items"] if i["scenario"] == "07")["id"]
    client.post(f"/api/runs/{rid}/review", json={"action": "reject", "note": "Vendor confirmed no bank change; "
                                                 "fraud attempt", "reviewer_name": "R"})
    assert client.get("/api/review-queue").json()["counts"]["review"] == before - 1


def test_run_detail_file_thumb_and_sse_snapshot(client):
    rid = client.post("/api/runs/demo/01").json()["runs"][0]["run_id"]
    d = wait(client, rid)
    assert [s["stage"] for s in d["steps"]][0] == "receive" and len(d["steps"]) == 9
    assert d["expected"]["expected_decision"] == "AUTO_APPROVED"
    assert client.get(f"/api/runs/{rid}/file").headers["content-type"] == "application/pdf"
    assert client.get(f"/api/runs/{rid}/thumbs/1").status_code == 200
    with client.stream("GET", f"/api/runs/{rid}/events") as s:
        body = "".join(s.iter_text())
    assert "event: snapshot" in body and "event: run_completed" in body


def test_list_filters_and_search(client):
    run_all(client)
    assert client.get("/api/runs?decision=REJECTED").json()["total"] == 3
    assert client.get("/api/runs?q=Orion").json()["total"] == 2
    assert client.get("/api/runs?vendor=V004").json()["total"] == 2


def test_policy_edit_simulate_and_reset(client):
    run_all(client)
    sim = client.post("/api/policy/simulate", json={"policy": {"tolerances": {"po_overbill_pct": 20}}}).json()
    changed = [x for x in sim["items"] if x["changed"]]
    assert len(changed) == 1 and changed[0]["proposed"] == "AUTO_APPROVED"
    assert client.put("/api/policy", json={"policy": {"tolerances": {"unit_price_pct": 900}}}).status_code == 422
    v0 = client.get("/api/policy").json()["version"]
    res = client.put("/api/policy", json={"policy": {"approval": {"auto_approve_ceiling_inr": 100000}}}).json()
    assert res["version"] != v0 and not res["is_default"]
    rid = client.post("/api/runs/demo/02").json()["runs"][0]["run_id"]
    r = wait(client, rid)
    assert r["decision"] == "REJECTED"  # duplicate of the earlier 02 run
    assert client.post("/api/policy/reset").json()["is_default"]


def test_reset_clears_runs(client):
    run_all(client)
    client.post("/api/demo/reset")
    assert client.get("/api/runs").json()["total"] == 0
    assert all(p["consumed"] == "0.00" for p in client.get("/api/masters/pos").json()["items"])


def test_masters(client):
    v = client.get("/api/masters/vendors").json()
    assert len(v["items"]) == 7 and v["buyer"]["gstin"] == "06AAJCA3412K1ZU"
    grns = client.get("/api/masters/grns").json()["items"]
    assert any(g["partial"] for g in grns)
    assert client.get("/api/masters/nope").status_code == 404
    assert len(client.get("/api/rules").json()["items"]) > 25
