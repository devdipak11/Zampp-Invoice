"""Per-run asyncio event bus feeding the SSE endpoints.

Channels: a run id (live run view) and "all" (dashboard / review queue refresh).
Publishing is safe from worker threads via `publish_threadsafe`.
"""
from __future__ import annotations

import asyncio
from collections import defaultdict
from typing import Any

_subscribers: dict[Any, set[asyncio.Queue]] = defaultdict(set)
_loop: asyncio.AbstractEventLoop | None = None


def bind_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _loop
    _loop = loop


def subscribe(channel: Any) -> asyncio.Queue:
    q: asyncio.Queue = asyncio.Queue(maxsize=1000)
    _subscribers[channel].add(q)
    return q


def unsubscribe(channel: Any, q: asyncio.Queue) -> None:
    _subscribers[channel].discard(q)
    if not _subscribers[channel]:
        _subscribers.pop(channel, None)


def publish(channel: Any, event: dict) -> None:
    for q in list(_subscribers.get(channel, ())):
        try:
            q.put_nowait(event)
        except asyncio.QueueFull:
            pass


def publish_run_event(event: dict) -> None:
    run_id = event.get("run_id") or (event.get("run") or {}).get("id")
    publish(run_id, event)
    if event["type"] in ("run_started", "run_completed", "run_queued", "run_reviewed", "demo_reset"):
        publish("all", event)


def publish_threadsafe(event: dict) -> None:
    if _loop is None or _loop.is_closed():
        return
    _loop.call_soon_threadsafe(publish_run_event, event)
