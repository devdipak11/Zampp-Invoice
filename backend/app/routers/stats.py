"""Dashboard KPIs and chart series. Everything is computed from the runs table so it reconciles with it."""
from __future__ import annotations

from collections import Counter
from datetime import timedelta, timezone
from decimal import Decimal
from statistics import median

from fastapi import APIRouter, Depends
from sqlmodel import Session, select

from ..db import get_session
from ..models import Run
from ..rules.catalog import RULES

router = APIRouter(prefix="/api")
IST = timezone(timedelta(hours=5, minutes=30))
DECISIONS = ["AUTO_APPROVED", "NEEDS_REVIEW", "NEEDS_INFO", "REJECTED"]


def compute_stats(runs: list[Run]) -> dict:
    done = [r for r in runs if r.status in ("completed", "failed")]
    n = len(done)
    auto = sum(1 for r in done if r.decision == "AUTO_APPROVED")
    in_review = [r for r in done if r.final_decision in ("NEEDS_REVIEW", "NEEDS_INFO")]
    approved = [r for r in done if r.final_decision in ("AUTO_APPROVED", "APPROVED")]
    rejected = [r for r in done if r.final_decision == "REJECTED"]
    value = sum((r.total for r in done if r.total is not None), Decimal("0.00"))
    held = sum((r.total for r in in_review if r.total is not None), Decimal("0.00"))
    value_approved = sum((r.total for r in approved if r.total is not None), Decimal("0.00"))
    durations = [r.duration_ms for r in done if r.duration_ms is not None]

    by_day: dict[str, Counter] = {}
    for r in done:
        day = (r.created_at.replace(tzinfo=r.created_at.tzinfo or timezone.utc)).astimezone(IST).date().isoformat()
        by_day.setdefault(day, Counter())[r.decision or "NEEDS_REVIEW"] += 1
    series = [{"date": d, **{k: c.get(k, 0) for k in DECISIONS}} for d, c in sorted(by_day.items())]

    # The deciding (first) reason of each run that was not auto-approved — matches the runs table's "top reason".
    reasons: Counter = Counter()
    for r in done:
        if r.decision != "AUTO_APPROVED" and r.reason_codes:
            reasons[r.reason_codes[0]] += 1
    top = [{"rule_id": k, "label": RULES.get(k, {}).get("short", k), "count": v} for k, v in reasons.most_common(8)]

    return {
        "processed": n,
        "auto_approved": auto,
        "auto_approval_rate": round(auto / n, 4) if n else None,
        "in_review": sum(1 for r in in_review if r.final_decision == "NEEDS_REVIEW"),
        "awaiting_vendor": sum(1 for r in in_review if r.final_decision == "NEEDS_INFO"),
        "approved_total": len(approved),
        "human_approved": sum(1 for r in approved if r.final_decision == "APPROVED"),
        "rejected": len(rejected),
        "value_processed": f"{value:.2f}",
        "value_held": f"{held:.2f}",
        "value_approved": f"{value_approved:.2f}",
        "median_duration_ms": int(median(durations)) if durations else None,
        "running": sum(1 for r in runs if r.status == "running"),
        "queued": sum(1 for r in runs if r.status == "queued"),
        "decisions_by_day": series,
        "decision_counts": {k: sum(1 for r in done if r.decision == k) for k in DECISIONS},
        "top_hold_reasons": top,
        "sources": dict(Counter(r.source for r in done)),
    }


@router.get("/stats")
def stats(session: Session = Depends(get_session)):
    return compute_stats(list(session.exec(select(Run)).all()))
