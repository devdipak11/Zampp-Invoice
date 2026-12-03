"""Orchestrates the nine stages: persists each step, emits live events, never crashes a run.

`execute_run(run_id, emit)` is synchronous (one thread per run); the async worker in app.worker wraps it and
forwards events to the SSE bus. Tests call it directly.
"""
from __future__ import annotations

import logging
import time
import traceback
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from typing import Callable

from sqlmodel import Session, delete, select

from ..config import get_policy, get_settings, policy_version
from ..db import get_engine
from ..models import Draft, Invoice, POConsumption, PurchaseOrder, RuleResult, Run, RunStep, Vendor, utcnow
from . import decide as decide_mod
from .duplicates import duplicate_check
from .explain import dumps, erp_payload, summarize, template_summary, vendor_emails
from .extract import extract
from .intake import receive
from .matching import po_match
from .normalize import normalize
from .read_document import read_document, storage_dir
from .types import RunContext, StageOutcome, fail
from .validate import validate
from .vendor import vendor_check

log = logging.getLogger("matchbook.runner")

STAGES: list[tuple[str, str]] = [
    ("receive", "Receive"),
    ("read", "Read document"),
    ("extract", "Extract"),
    ("validate", "Validate"),
    ("vendor", "Vendor check"),
    ("duplicates", "Duplicate check"),
    ("match", "PO & receipt match"),
    ("decide", "Decide"),
    ("explain", "Explain & act"),
]
CHECK_STAGES = {"validate", "vendor", "duplicates", "match"}

Emit = Callable[[dict], None]


def _noop(_: dict) -> None:
    pass


# ----------------------------------------------------------------------------------------------- serializers
def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def step_json(s: RunStep) -> dict:
    return {"stage": s.stage, "order": s.order, "label": s.label, "status": s.status,
            "started_at": iso(s.started_at), "finished_at": iso(s.finished_at), "duration_ms": s.duration_ms,
            "summary": s.summary, "notes": s.notes}


def rule_json(r: RuleResult) -> dict:
    return {"rule_id": r.rule_id, "title": r.title, "stage": r.stage, "outcome": r.outcome, "severity": r.severity,
            "message": r.message, "evidence": r.evidence}


def run_brief(r: Run) -> dict:
    return {
        "id": r.id, "file_name": r.file_name, "status": r.status, "decision": r.decision,
        "final_decision": r.final_decision, "severity": r.severity, "reason_codes": r.reason_codes or [],
        "vendor_id": r.vendor_id, "vendor_name": r.vendor_name, "invoice_number": r.invoice_number,
        "total": f"{r.total:.2f}" if r.total is not None else None, "duration_ms": r.duration_ms,
        "created_at": iso(r.created_at), "started_at": iso(r.started_at), "finished_at": iso(r.finished_at),
        "source": r.source, "scenario": r.scenario, "doc_kind": r.doc_kind, "pages": r.pages,
        "extraction_source": r.extraction_source, "review_question": r.review_question,
        "suggested_action": r.suggested_action, "suggested_po": r.suggested_po, "summary": r.summary,
        "summary_source": r.summary_source, "policy_version": r.policy_version, "error": r.error,
        "llm_provider": r.llm_provider, "tokens_in": r.tokens_in, "tokens_out": r.tokens_out,
    }


# ----------------------------------------------------------------------------------------------- creation
def create_run(session: Session, data: bytes, file_name: str, source: str = "upload",
               scenario: str | None = None) -> Run:
    run = Run(file_name=file_name, source=source, scenario=scenario, status="queued", file_size=len(data))
    session.add(run)
    session.commit()
    session.refresh(run)
    path = storage_dir(run.id) / "original.pdf"
    path.write_bytes(data)
    run.stored_path = str(path)
    for i, (stage, label) in enumerate(STAGES, start=1):
        session.add(RunStep(run_id=run.id, stage=stage, order=i, label=label, status="pending"))
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def reset_run_steps(session: Session, run_id: int) -> None:
    """Used when a run interrupted by a restart is re-queued."""
    for model in (RuleResult, Draft, Invoice, POConsumption):
        session.exec(delete(model).where(model.run_id == run_id))
    for s in session.exec(select(RunStep).where(RunStep.run_id == run_id)).all():
        s.status, s.started_at, s.finished_at, s.duration_ms, s.summary, s.output, s.notes = \
            "pending", None, None, None, None, {}, None
        session.add(s)
    session.commit()


# ----------------------------------------------------------------------------------------------- execution
def execute_run(run_id: int, emit: Emit = _noop) -> None:
    engine = get_engine()
    with Session(engine, expire_on_commit=False) as session:
        run = session.get(Run, run_id)
        if run is None:
            return
        policy = get_policy()
        ctx = RunContext(run_id=run.id, file_path=Path(run.stored_path), file_name=run.file_name, policy=policy,
                         source=run.source)
        run.status = "running"
        run.started_at = utcnow()
        run.policy_version = policy_version(policy)
        session.add(run)
        session.commit()
        emit({"type": "run_started", "run": run_brief(run)})
        steps = {s.stage: s for s in session.exec(select(RunStep).where(RunStep.run_id == run.id))}

        halted: str | None = None  # reason checking stages are skipped
        t0 = time.perf_counter()

        def run_stage(stage: str, fn: Callable[[], StageOutcome]) -> StageOutcome | None:
            nonlocal halted
            step = steps[stage]
            step.status = "running"
            step.started_at = utcnow()
            session.add(step)
            session.commit()
            emit({"type": "step_started", "run_id": run_id, "step": step_json(step)})
            st = time.perf_counter()
            try:
                outcome = fn()
                error = None
            except Exception as exc:  # a stage error never crashes the run
                log.warning("stage %s failed for run %s: %s", stage, run_id, exc)
                outcome = None
                error = exc
            step.finished_at = utcnow()
            step.duration_ms = int((time.perf_counter() - st) * 1000)
            if outcome is not None:
                step.status = outcome.status
                step.summary = outcome.summary
                step.output = _jsonable(outcome.output)
                for r in outcome.rules:
                    ctx.rules.append(r)
                    session.add(RuleResult(run_id=run_id, rule_id=r.rule_id, title=r.title, stage=stage,
                                           outcome=r.outcome, severity=r.severity, message=r.message,
                                           evidence=_jsonable(r.evidence)))
                session.add(step)
                session.commit()
                emit({"type": "step_completed", "run_id": run_id, "step": step_json(step),
                      "rules": [r.as_dict() for r in outcome.rules]})
            else:
                friendly = str(error) if isinstance(error, Exception) and str(error) else type(error).__name__
                msg = f"The {dict(STAGES)[stage].lower()} step could not finish: {friendly}"
                r = fail("R-SYS-01", msg, "high", stage=stage, error=type(error).__name__)
                ctx.rules.append(r)
                ctx.errors.append(msg)
                session.add(RuleResult(run_id=run_id, rule_id=r.rule_id, title=r.title, stage=stage,
                                       outcome=r.outcome, severity=r.severity, message=r.message,
                                       evidence=r.evidence))
                step.status = "failed"
                step.summary = msg
                step.notes = "".join(traceback.format_exception_only(type(error), error)).strip()[:2000]
                session.add(step)
                session.commit()
                emit({"type": "step_failed", "run_id": run_id, "step": step_json(step), "rules": [r.as_dict()]})
                halted = halted or "system_error"
            return outcome

        def skip(stage: str, why: str) -> None:
            step = steps[stage]
            step.status = "skipped"
            step.summary = why
            session.add(step)
            session.commit()
            emit({"type": "step_completed", "run_id": run_id, "step": step_json(step), "rules": []})

        # 1 receive
        o = run_stage("receive", lambda: receive(ctx))
        if o is not None and o.halt:
            halted = "unreadable"
        run.file_hash = ctx.file_hash
        run.pages = ctx.pages
        session.add(run)
        session.commit()
        # 2 read, 3 extract
        for stage, fn in (("read", lambda: read_document(ctx)), ("extract", lambda: extract(ctx))):
            if halted:
                skip(stage, _skip_reason(halted))
                continue
            o = run_stage(stage, fn)
            if o is not None and o.halt:
                halted = o.halt_reason
        run.doc_kind = ctx.doc_kind
        # 4-7 checks
        for stage, fn in (("validate", lambda: validate(ctx, session)),
                          ("vendor", lambda: vendor_check(ctx, session)),
                          ("duplicates", lambda: duplicate_check(ctx, session)),
                          ("match", lambda: po_match(ctx, session))):
            if halted == "not_invoice" and stage == "vendor" and                     (ctx.extraction or {}).get("document_type") not in (None, "other"):
                run_stage(stage, fn)  # a proforma/quotation still has a sender to notify
                continue
            if halted:
                skip(stage, _skip_reason(halted))
                continue
            run_stage(stage, fn)

        # persist the invoice record (used by later duplicate checks)
        _save_invoice(session, ctx)

        # 8 decide
        def do_decide() -> StageOutcome:
            extra = []
            if ctx.inv is not None and not halted:
                rule = decide_mod.approval_ceiling_rule(ctx.inv.total, ctx.policy)
                if rule:
                    extra.append(rule)
            ctx.rules.extend(extra)
            ctx.decision = decide_mod.decide(ctx.rules, _facts(ctx))
            d = ctx.decision
            out = StageOutcome(summary=_decision_summary(d), rules=extra, output={"decision": d.as_dict()})
            ctx.rules = [r for r in ctx.rules if r not in extra]  # run_stage re-adds them
            return out

        o = run_stage("decide", do_decide)
        if ctx.decision is None:  # decide itself failed
            ctx.decision = decide_mod.Decision("NEEDS_REVIEW", 4, "high", ["R-SYS-01"],
                                               review_question="The system could not reach a decision. Review by hand?",
                                               suggested_action="Re-run the invoice, or review it by hand.")
        steps["decide"].status = {"AUTO_APPROVED": "passed", "REJECTED": "failed"}.get(ctx.decision.decision, "warned")
        session.add(steps["decide"])
        session.commit()

        # 9 explain & act
        result: dict = {}

        def do_explain() -> StageOutcome:
            d = ctx.decision
            text, source = summarize(ctx, d)
            result["summary"], result["summary_source"] = text, source
            made = []
            for e in vendor_emails(ctx, d):
                session.add(Draft(run_id=run_id, kind="vendor_email", purpose=e["purpose"], to=e["to"],
                                  subject=e["subject"], body=e["body"]))
                made.append(e["purpose"])
            consumed = None
            if d.decision == "AUTO_APPROVED" and ctx.vendor is not None and ctx.inv is not None:
                payload = erp_payload(ctx, {"type": "auto", "by": "Matchbook AP rules",
                                            "at": iso(utcnow())})
                session.add(Draft(run_id=run_id, kind="erp_payload", purpose="approval", to="ERP",
                                  subject=f"AP invoice {ctx.inv.invoice_number}", body=dumps(payload)))
                made.append("erp_payload")
                if ctx.po is not None and ctx.inv.total is not None:
                    session.add(POConsumption(po_number=ctx.po.po_number, run_id=run_id, amount=ctx.inv.total,
                                              kind="auto"))
                    consumed = f"{ctx.inv.total:.2f}"
            session.commit()
            parts = []
            if "erp_payload" in made:
                parts.append("ERP posting drafted")
            if consumed:
                parts.append(f"{ctx.po.po_number} balance updated")
            emails = [m for m in made if m != "erp_payload"]
            if emails:
                parts.append(f"{len(emails)} vendor email{'s' if len(emails) > 1 else ''} drafted")
            parts.append("summary by " + ("the language model" if source == "llm" else "template"))
            return StageOutcome(summary=" · ".join(parts), output={"summary": text, "summary_source": source,
                                                                    "drafts": made, "po_consumed": consumed})

        run_stage("explain", do_explain)
        if "summary" not in result:
            result["summary"] = template_summary(ctx, ctx.decision) if ctx.inv or ctx.errors else \
                "Held for review: the system could not finish checking this invoice."
            result["summary_source"] = "template"

        d = ctx.decision
        run = session.get(Run, run_id)
        run.status = "completed"
        run.decision = d.decision
        run.final_decision = d.decision
        run.severity = d.severity
        run.reason_codes = d.reason_codes
        run.review_question = d.review_question
        run.suggested_action = d.suggested_action
        run.suggested_po = d.suggested_po
        run.summary = result["summary"]
        run.summary_source = result["summary_source"]
        run.extraction_source = ctx.extraction_source
        run.llm_provider = ctx.llm_provider
        run.tokens_in, run.tokens_out = ctx.tokens_in, ctx.tokens_out
        run.doc_kind = ctx.doc_kind
        f = _facts(ctx)
        run.vendor_id = ctx.vendor.id if ctx.vendor else None
        run.vendor_name = f["vendor_name"]
        run.invoice_number = f["invoice_number"] or None
        run.total = f["total"]
        run.error = "; ".join(ctx.errors) or None
        run.finished_at = utcnow()
        run.duration_ms = int((time.perf_counter() - t0) * 1000)
        session.add(run)
        session.commit()
        emit({"type": "run_completed", "run_id": run_id, "run": run_brief(run)})


def _skip_reason(halted: str) -> str:
    return {"unreadable": "Skipped — the file could not be read",
            "not_invoice": "Skipped — not a tax invoice",
            "system_error": "Skipped — an earlier step could not finish"}.get(halted, "Skipped")


def _facts(ctx: RunContext) -> dict:
    ext = ctx.extraction or {}
    inv = ctx.inv
    return {
        "vendor_name": ctx.vendor.legal_name if ctx.vendor else ((ext.get("vendor") or {}).get("name") or None),
        "invoice_number": inv.invoice_number if inv else (ext.get("invoice_number") or None),
        "total": inv.total if inv else _maybe_total(ext),
    }


def _maybe_total(ext: dict) -> Decimal | None:
    t = ext.get("total")
    try:
        return Decimal(str(t)).quantize(Decimal("0.01")) if t not in (None, "") else None
    except Exception:
        return None


def _decision_summary(d) -> str:
    label = {"AUTO_APPROVED": "Auto-approved", "NEEDS_REVIEW": "Needs review", "NEEDS_INFO": "Needs information",
             "REJECTED": "Rejected"}[d.decision]
    if d.decision == "NEEDS_REVIEW" and d.severity == "critical":
        label += " · critical"
    if d.reason_codes:
        label += " · " + ", ".join(d.reason_codes[:4])
    elif d.notes:
        label += f" · {len(d.notes)} note{'s' if len(d.notes) > 1 else ''}"
    return label


def _save_invoice(session: Session, ctx: RunContext) -> None:
    if ctx.simulate or ctx.extraction is None:
        return
    inv = ctx.inv or normalize(ctx.extraction)
    row = session.exec(select(Invoice).where(Invoice.run_id == ctx.run_id)).first() or Invoice(run_id=ctx.run_id)
    row.vendor_id = ctx.vendor.id if ctx.vendor else None
    row.invoice_number = inv.invoice_number or None
    row.invoice_number_norm = inv.invoice_number_norm or None
    row.invoice_date = inv.invoice_date
    row.due_date = inv.due_date
    row.po_number = (ctx.match or {}).get("po_number") or (inv.po_reference or None)
    row.po_inferred = bool((ctx.match or {}).get("po_inferred"))
    row.subtotal, row.tax_total, row.total = inv.subtotal, inv.tax_total, inv.total
    row.bank_account_no = inv.bank_account_no or None
    row.extraction = ctx.extraction
    session.add(row)
    session.commit()


def _jsonable(obj):
    if isinstance(obj, Decimal):
        return f"{obj:.2f}"
    if isinstance(obj, dict):
        return {str(k): _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, datetime):
        return iso(obj)
    if hasattr(obj, "isoformat"):
        return obj.isoformat()
    return obj


# ----------------------------------------------------------------------------------------------- rebuild / simulate
def rebuild_context(session: Session, run: Run, policy: dict | None = None, simulate: bool = False) -> RunContext:
    """Reconstruct the decision-relevant context of a finished run from stored data (no model call)."""
    inv_row = session.exec(select(Invoice).where(Invoice.run_id == run.id)).first()
    ctx = RunContext(run_id=run.id, file_path=Path(run.stored_path), file_name=run.file_name,
                     policy=policy or get_policy(), simulate=simulate)
    ctx.file_hash = run.file_hash
    ctx.doc_kind = run.doc_kind
    ctx.extraction_source = run.extraction_source
    if inv_row is not None:
        ctx.extraction = inv_row.extraction
        ctx.inv = normalize(inv_row.extraction)
        if run.vendor_id:
            ctx.vendor = session.get(Vendor, run.vendor_id)
        match_step = session.exec(select(RunStep).where(RunStep.run_id == run.id, RunStep.stage == "match")).first()
        ctx.match = (match_step.output if match_step else {}) or {}
        if ctx.match.get("po_number"):
            ctx.po = session.get(PurchaseOrder, ctx.match["po_number"])
    return ctx


def simulate_run(session: Session, run: Run, policy: dict) -> dict:
    """Re-decide a past run under another policy using its stored extraction (what-if; nothing is written)."""
    base = rebuild_context(session, run, policy, simulate=True)
    if base.extraction is None:
        return {"run_id": run.id, "decision": run.decision, "reason_codes": run.reason_codes, "skipped": True}
    ctx = RunContext(run_id=run.id, file_path=base.file_path, file_name=run.file_name, policy=policy, simulate=True)
    ctx.file_hash, ctx.extraction = run.file_hash, base.extraction
    rules = []
    if (base.extraction or {}).get("document_type", "other") != "tax_invoice":
        rules.append(fail("R-DOC-01", "Not a tax invoice.", "critical",
                          document_type=base.extraction.get("document_type")))
    else:
        for fn in (lambda: validate(ctx, session), lambda: vendor_check(ctx, session),
                   lambda: duplicate_check(ctx, session), lambda: po_match(ctx, session)):
            try:
                rules.extend(fn().rules)
            except Exception as exc:
                rules.append(fail("R-SYS-01", str(exc), "high"))
                break
        if ctx.inv is not None:
            r = decide_mod.approval_ceiling_rule(ctx.inv.total, policy)
            if r:
                rules.append(r)
    ctx.rules = rules
    d = decide_mod.decide(rules, _facts(ctx))
    return {"run_id": run.id, "decision": d.decision, "reason_codes": d.reason_codes, "severity": d.severity,
            "review_question": d.review_question}


__all__ = ["STAGES", "execute_run", "create_run", "simulate_run", "rebuild_context", "run_brief", "step_json",
           "rule_json", "reset_run_steps", "get_settings"]
