"""Runs: upload, demo scenarios, list, detail, live events (SSE), original file and thumbnails, re-run."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from sqlalchemy import func, or_
from sqlmodel import Session, select

from .. import events, worker
from ..config import INVOICE_DIR, get_settings
from ..db import get_session
from ..models import Draft, Invoice, POConsumption, Review, RuleResult, Run, RunStep
from ..pipeline.intake import check_upload
from ..pipeline.runner import create_run, iso, rule_json, run_brief, step_json
from ..ratelimit import upload_limiter

router = APIRouter(prefix="/api")


def manifest() -> list[dict]:
    p = INVOICE_DIR / "MANIFEST.json"
    return json.loads(p.read_text(encoding="utf-8"))["scenarios"] if p.exists() else []


@router.post("/runs")
async def upload_runs(request: Request, files: list[UploadFile] = File(...), session: Session = Depends(get_session)):
    ip = request.client.host if request.client else "unknown"
    created, rejected = [], []
    max_mb = get_settings().max_upload_mb
    for f in files:
        if not upload_limiter.allow(ip):
            rejected.append({"file_name": f.filename, "error": "Upload limit reached for this hour. Try again later."})
            continue
        data = await f.read()
        problem = check_upload(data, max_mb)
        if problem:
            rejected.append({"file_name": f.filename, "error": problem})
            continue
        run = create_run(session, data, Path(f.filename or "invoice.pdf").name, source="upload")
        created.append({"run_id": run.id, "file_name": run.file_name})
    if not created and rejected:
        raise HTTPException(400, detail={"message": rejected[0]["error"], "rejected": rejected})
    for c in created:
        await worker.enqueue(c["run_id"])
    return {"runs": created, "rejected": rejected}


@router.post("/runs/demo/{scenario}")
async def run_demo(scenario: str, session: Session = Depends(get_session)):
    item = next((m for m in manifest() if m["scenario"] == scenario or m["file"] == scenario), None)
    if item is None:
        raise HTTPException(404, "Unknown demo scenario")
    data = (INVOICE_DIR / item["file"]).read_bytes()
    run = create_run(session, data, item["file"], source="demo", scenario=item["scenario"])
    await worker.enqueue(run.id)
    return {"runs": [{"run_id": run.id, "file_name": run.file_name}]}


@router.post("/runs/{run_id}/rerun")
async def rerun(run_id: int, session: Session = Depends(get_session)):
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    data = Path(run.stored_path).read_bytes()
    new = create_run(session, data, run.file_name, source=run.source, scenario=run.scenario)
    await worker.enqueue(new.id)
    return {"runs": [{"run_id": new.id, "file_name": new.file_name}]}


@router.get("/runs")
def list_runs(status: str | None = None, decision: str | None = None, vendor: str | None = None,
              q: str | None = None, source: str | None = None, page: int = 1, page_size: int = 25,
              ids: str | None = None, with_steps: bool = False, session: Session = Depends(get_session)):
    stmt = select(Run)
    count = select(func.count()).select_from(Run)
    conds = []
    if status:
        conds.append(Run.status == status)
    if decision:
        decisions = decision.split(",")
        conds.append(Run.final_decision.in_(decisions))
    if vendor:
        conds.append(Run.vendor_id == vendor)
    if source:
        conds.append(Run.source == source)
    if ids:
        wanted = [int(x) for x in ids.split(",") if x.strip().isdigit()][:200]
        conds.append(Run.id.in_(wanted))
    if q:
        like = f"%{q.strip()}%"
        conds.append(or_(Run.file_name.ilike(like), Run.vendor_name.ilike(like), Run.invoice_number.ilike(like)))
    for c in conds:
        stmt = stmt.where(c)
        count = count.where(c)
    total = session.exec(count).one()
    page_size = max(1, min(page_size, 200))
    rows = session.exec(stmt.order_by(Run.id.desc()).offset((max(page, 1) - 1) * page_size).limit(page_size)).all()
    items = [run_brief(r) for r in rows]
    if with_steps and rows:
        steps = session.exec(select(RunStep).where(RunStep.run_id.in_([r.id for r in rows]))
                             .order_by(RunStep.run_id, RunStep.order)).all()
        by_run: dict[int, list] = {}
        for st in steps:
            by_run.setdefault(st.run_id, []).append({"stage": st.stage, "label": st.label, "status": st.status})
        for it in items:
            it["steps"] = by_run.get(it["id"], [])
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def run_detail(session: Session, run: Run) -> dict:
    steps = session.exec(select(RunStep).where(RunStep.run_id == run.id).order_by(RunStep.order)).all()
    rules = session.exec(select(RuleResult).where(RuleResult.run_id == run.id).order_by(RuleResult.id)).all()
    inv = session.exec(select(Invoice).where(Invoice.run_id == run.id)).first()
    drafts = session.exec(select(Draft).where(Draft.run_id == run.id).order_by(Draft.id)).all()
    reviews = session.exec(select(Review).where(Review.run_id == run.id).order_by(Review.id)).all()
    consumption = session.exec(select(POConsumption).where(POConsumption.run_id == run.id)).all()
    expected = next((m for m in manifest() if m["scenario"] == run.scenario), None) if run.scenario else None
    out = run_brief(run)
    out.update({
        "file_hash": run.file_hash,
        "steps": [{**step_json(s), "output": s.output} for s in steps],
        "rules": [rule_json(r) for r in rules],
        "invoice": None if inv is None else {
            "invoice_number": inv.invoice_number, "invoice_date": inv.invoice_date.isoformat() if inv.invoice_date
            else None, "po_number": inv.po_number, "po_inferred": inv.po_inferred,
            "subtotal": _m(inv.subtotal), "tax_total": _m(inv.tax_total), "total": _m(inv.total),
            "extraction": inv.extraction,
        },
        "drafts": [{"id": d.id, "kind": d.kind, "purpose": d.purpose, "to": d.to, "subject": d.subject,
                    "body": d.body, "created_at": iso(d.created_at)} for d in drafts],
        "reviews": [{"id": r.id, "reviewer_name": r.reviewer_name, "action": r.action, "note": r.note,
                     "confirmed_po": r.confirmed_po, "approved_amount": _m(r.approved_amount),
                     "created_at": iso(r.created_at)} for r in reviews],
        "consumption": [{"po_number": c.po_number, "amount": _m(c.amount), "kind": c.kind,
                         "created_at": iso(c.created_at)} for c in consumption],
        "expected": expected,
        "queue_position": None,
    })
    return out


def _m(v):
    return f"{v:.2f}" if v is not None else None


@router.get("/runs/{run_id}")
def get_run(run_id: int, session: Session = Depends(get_session)):
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run_detail(session, run)


def _sse(event: dict) -> str:
    return f"event: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"


@router.get("/runs/{run_id}/events")
async def run_events(run_id: int, request: Request):
    """Replays persisted steps first, then streams live events until the run completes."""
    q = events.subscribe(run_id)

    async def gen():
        try:
            from ..db import session_scope

            with session_scope() as s:
                run = s.get(Run, run_id)
                if run is None:
                    yield _sse({"type": "error", "message": "Run not found"})
                    return
                steps = s.exec(select(RunStep).where(RunStep.run_id == run_id).order_by(RunStep.order)).all()
                yield _sse({"type": "snapshot", "run_id": run_id, "run": run_brief(run),
                            "steps": [step_json(x) for x in steps]})
                if run.status in ("completed", "failed"):
                    yield _sse({"type": "run_completed", "run_id": run_id, "run": run_brief(run)})
                    return
            while True:
                if await request.is_disconnected():
                    return
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(ev)
                if ev["type"] == "run_completed":
                    return
        finally:
            events.unsubscribe(run_id, q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/events")
async def all_events(request: Request):
    q = events.subscribe("all")

    async def gen():
        try:
            yield _sse({"type": "hello"})
            while True:
                if await request.is_disconnected():
                    return
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield ": keep-alive\n\n"
                    continue
                yield _sse(ev)
        finally:
            events.unsubscribe("all", q)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@router.get("/runs/{run_id}/file")
def run_file(run_id: int, session: Session = Depends(get_session)):
    run = session.get(Run, run_id)
    if run is None or not Path(run.stored_path).exists():
        raise HTTPException(404, "File not found")
    return FileResponse(run.stored_path, media_type="application/pdf",
                        headers={"Content-Disposition": f'inline; filename="{run.file_name}"'})


@router.get("/runs/{run_id}/thumbs/{n}")
def run_thumb(run_id: int, n: int, session: Session = Depends(get_session)):
    run = session.get(Run, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    p = Path(run.stored_path).parent / f"thumb_{n}.png"
    if not p.exists():
        raise HTTPException(404, "Thumbnail not found")
    return FileResponse(p, media_type="image/png")
