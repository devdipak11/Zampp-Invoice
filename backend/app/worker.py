"""Background run queue. Runs execute one at a time by default (WORKER_CONCURRENCY), which keeps free-tier
LLM usage under the per-minute limit and keeps duplicate detection strictly ordered."""
from __future__ import annotations

import asyncio
import logging

from sqlmodel import Session, select

from . import events
from .config import get_settings
from .db import get_engine
from .models import Run
from .pipeline.runner import execute_run, reset_run_steps, run_brief

log = logging.getLogger("matchbook.worker")
_queue: asyncio.Queue[int] | None = None
_tasks: list[asyncio.Task] = []


def queue() -> asyncio.Queue[int]:
    global _queue
    if _queue is None:
        _queue = asyncio.Queue()
    return _queue


async def enqueue(run_id: int) -> None:
    await queue().put(run_id)
    with Session(get_engine()) as s:
        run = s.get(Run, run_id)
        if run:
            events.publish_run_event({"type": "run_queued", "run_id": run_id, "run": run_brief(run)})


async def _worker(n: int) -> None:
    q = queue()
    while True:
        run_id = await q.get()
        try:
            await asyncio.to_thread(execute_run, run_id, events.publish_threadsafe)
        except Exception:  # pragma: no cover - execute_run already contains stage errors
            log.exception("run %s crashed", run_id)
            with Session(get_engine()) as s:
                run = s.get(Run, run_id)
                if run and run.status != "completed":
                    run.status, run.decision, run.final_decision = "failed", "NEEDS_REVIEW", "NEEDS_REVIEW"
                    run.reason_codes = ["R-SYS-01"]
                    run.summary = "Held for review: the system could not finish processing this invoice."
                    s.add(run)
                    s.commit()
        finally:
            q.task_done()


async def start() -> None:
    global _queue
    _queue = asyncio.Queue()  # bound to this event loop (a fresh one per app start, e.g. in tests)
    events.bind_loop(asyncio.get_running_loop())
    # Re-queue anything interrupted by a restart.
    with Session(get_engine()) as s:
        pending = s.exec(select(Run).where(Run.status.in_(["queued", "running"])).order_by(Run.id)).all()
        for run in pending:
            if run.status == "running":
                reset_run_steps(s, run.id)
                run.status = "queued"
                s.add(run)
        s.commit()
        ids = [r.id for r in pending]
    for i in range(max(1, get_settings().worker_concurrency)):
        _tasks.append(asyncio.create_task(_worker(i)))
    for rid in ids:
        await queue().put(rid)


async def stop() -> None:
    global _queue
    for t in _tasks:
        t.cancel()
    _tasks.clear()
    _queue = None


def pending_count() -> int:
    return queue().qsize() if _queue else 0
