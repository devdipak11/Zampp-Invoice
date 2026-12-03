"""Demo helpers, policy (view / edit / what-if), health and quota."""
from __future__ import annotations

import asyncio
import re

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlmodel import Session, select

from .. import events, worker
from ..config import INVOICE_DIR, ROOT_DIR, get_policy, get_settings, load_default_policy, merge_policy, \
    policy_version, set_policy
from ..db import get_engine, get_session
from ..llm.router import quota_health
from ..models import Run, Setting
from ..pipeline.runner import create_run, simulate_run
from ..ratelimit import upload_limiter
from ..seed import reset_demo
from .runs import manifest

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    s = get_settings()
    db_ok = True
    try:
        with get_engine().connect() as c:
            c.execute(text("SELECT 1"))
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "db": "ok" if db_ok else "error",
            "database": "postgres" if "postgresql" in s.db_url else "sqlite",
            "extraction_mode": s.extraction_mode, "explain_mode": s.explain_mode,
            "llm_configured": bool(s.gemini_api_key and s.llm_model) or bool(s.groq_api_key and s.groq_model),
            "passcode_required": bool(s.app_passcode), "queue": worker.pending_count()}


@router.get("/quota")
def quota():
    return quota_health()


@router.get("/demo/scenarios")
def scenarios():
    return {"items": manifest()}


@router.post("/demo/reset")
async def demo_reset():
    await asyncio.to_thread(reset_demo)
    upload_limiter.reset()
    events.publish_run_event({"type": "demo_reset", "run_id": None})
    return {"ok": True}


@router.post("/demo/run-all")
async def run_all(session: Session = Depends(get_session), group: str | None = None):
    created = []
    for item in manifest():
        if group and item["group"] != group:
            continue
        run = create_run(session, (INVOICE_DIR / item["file"]).read_bytes(), item["file"], source="demo",
                         scenario=item["scenario"])
        created.append({"run_id": run.id, "file_name": run.file_name})
    for c in created:
        await worker.enqueue(c["run_id"])
    return {"runs": created}


@router.get("/process-map")
def process_map():
    p = ROOT_DIR / "docs" / "PROCESS_MAP.md"
    text_ = p.read_text(encoding="utf-8") if p.exists() else ""
    blocks = re.findall(r"```mermaid\n(.*?)```", text_, re.S)
    return {"diagrams": blocks}


# ----------------------------------------------------------------------------------------------- policy
class PolicyIn(BaseModel):
    policy: dict


NUMERIC_BOUNDS = {
    ("tolerances", "unit_price_pct"): (0, 50), ("tolerances", "unit_price_abs_inr"): (0, 1_000_000),
    ("tolerances", "total_rounding_inr"): (0, 100), ("tolerances", "rounding_note_inr"): (0, 1000),
    ("tolerances", "po_overbill_pct"): (0, 100), ("duplicates", "window_days"): (0, 365),
    ("duplicates", "invoice_no_similarity"): (50, 100), ("extraction", "min_field_confidence"): (0, 1),
    ("extraction", "max_pages"): (1, 50), ("approval", "auto_approve_ceiling_inr"): (0, 1_000_000_000),
    ("po_inference", "min_score"): (0, 1), ("po_inference", "min_margin"): (0, 1),
    ("vendor_match", "name_similarity"): (50, 100),
}


def validate_policy(p: dict) -> dict:
    merged = merge_policy(load_default_policy(), p)
    for (section, key), (lo, hi) in NUMERIC_BOUNDS.items():
        v = merged.get(section, {}).get(key)
        try:
            fv = float(v)
        except (TypeError, ValueError):
            raise HTTPException(422, f"{section}.{key} must be a number")
        if not (lo <= fv <= hi):
            raise HTTPException(422, f"{section}.{key} must be between {lo} and {hi}")
    for key in ("require_po", "auto_approve_inferred_po"):
        if not isinstance(merged["approval"].get(key), bool):
            raise HTTPException(422, f"approval.{key} must be true or false")
    return merged


def _policy_response(p: dict) -> dict:
    default = load_default_policy()
    return {"policy": p, "version": policy_version(p), "default_version": policy_version(default),
            "is_default": policy_version(p) == policy_version(default), "default": default}


@router.get("/policy")
def get_policy_api():
    return _policy_response(get_policy())


@router.put("/policy")
def put_policy(body: PolicyIn, session: Session = Depends(get_session)):
    merged = validate_policy(body.policy)
    row = session.get(Setting, "policy") or Setting(key="policy")
    row.value = merged
    session.add(row)
    session.commit()
    set_policy(merged)
    return _policy_response(merged)


@router.post("/policy/reset")
def reset_policy(session: Session = Depends(get_session)):
    row = session.get(Setting, "policy")
    if row:
        session.delete(row)
        session.commit()
    set_policy(None)
    return _policy_response(get_policy())


@router.post("/policy/simulate")
def simulate(body: PolicyIn, session: Session = Depends(get_session)):
    """Re-decide every finished run under the proposed policy (stored extractions; nothing is written)."""
    proposed = validate_policy(body.policy)
    current = get_policy()
    runs = session.exec(select(Run).where(Run.status == "completed").order_by(Run.id)).all()
    rows = []
    for r in runs:
        now = simulate_run(session, r, current)
        new = simulate_run(session, r, proposed)
        rows.append({"run_id": r.id, "file_name": r.file_name, "vendor_name": r.vendor_name,
                     "total": f"{r.total:.2f}" if r.total is not None else None,
                     "recorded": r.decision, "current": now["decision"], "proposed": new["decision"],
                     "current_reasons": now["reason_codes"], "proposed_reasons": new["reason_codes"],
                     "changed": now["decision"] != new["decision"]})
    return {"version": policy_version(proposed), "items": rows,
            "changed": sum(1 for x in rows if x["changed"]), "total": len(rows)}


def load_policy_override() -> None:
    from ..db import session_scope

    with session_scope() as s:
        row = s.get(Setting, "policy")
        if row and row.value:
            set_policy(merge_policy(load_default_policy(), row.value))
