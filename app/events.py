"""In-memory per-job event bus for the live run view.

The sync orchestrator (running in a thread via asyncio.to_thread) publishes
events; async subscribers (the SSE handler) consume them. We notify across
threads via loop.call_soon_threadsafe.

Persistence is in-memory only — events are kept for the lifetime of the
process. A subscriber that connects mid-run gets the full history first
(replay), then live events until a terminal stage arrives.

This is intentionally small. Real distributed event-streaming would belong
in Redis or similar; for a single-process personal tool the dict is enough.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from collections.abc import AsyncIterator
from typing import Any

log = logging.getLogger(__name__)

_TERMINAL_STAGES = {"complete", "failed"}

_history: dict[str, list[dict[str, Any]]] = defaultdict(list)
_subscribers: dict[str, list[asyncio.Queue[dict[str, Any]]]] = defaultdict(list)
_loop: asyncio.AbstractEventLoop | None = None


def set_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Called once during FastAPI startup so sync publishers can hop threads."""
    global _loop
    _loop = loop


def publish(job_id: str, stage: str, message: str, **data: Any) -> None:
    """Sync-safe: append an event and notify any active async subscribers."""
    event: dict[str, Any] = {
        "ts": time.time(),
        "job_id": job_id,
        "stage": stage,
        "message": message,
        **data,
    }
    _history[job_id].append(event)
    if _loop is None:
        return
    for q in list(_subscribers.get(job_id, [])):
        try:
            _loop.call_soon_threadsafe(q.put_nowait, event)
        except RuntimeError:
            # Loop is closing; ignore.
            pass


async def subscribe(job_id: str) -> AsyncIterator[dict[str, Any]]:
    """Replay history, then yield live events until a terminal stage."""
    # Snapshot history before subscribing so we don't double-deliver an
    # event that races between replay and queue creation.
    for event in list(_history[job_id]):
        yield event
        if event.get("stage") in _TERMINAL_STAGES:
            return

    q: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
    _subscribers[job_id].append(q)
    try:
        while True:
            try:
                event = await asyncio.wait_for(q.get(), timeout=300.0)
            except TimeoutError:
                # Heartbeat: tell the client we're still alive.
                yield {"ts": time.time(), "job_id": job_id, "stage": "heartbeat", "message": ""}
                continue
            yield event
            if event.get("stage") in _TERMINAL_STAGES:
                return
    finally:
        try:
            _subscribers[job_id].remove(q)
        except ValueError:
            pass


def clear(job_id: str) -> None:
    """Drop event history for a job. Useful in tests."""
    _history.pop(job_id, None)
    _subscribers.pop(job_id, None)
