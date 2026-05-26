"""Queue + batching HTTP routes (ADR-008).

POST /queue       — enqueue a JD (with raw page_html); server parses authoritatively.
GET  /queue       — list recent queue jobs (for the extension inbox view).
GET  /queue/{id}  — single job status.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field

from app.api.jobs import JobStore, get_job_store
from app.api.routes import require_api_key
from app.config import get_settings
from app.generation.orchestrator import run_pipeline
from app.queue import store as qstore
from app.queue.parser import parse as parse_jd
from app.queue.worker import get_worker
from app.schemas import JobInput

log = logging.getLogger(__name__)
router = APIRouter(prefix="/queue", tags=["queue"])


# ---------- request models ----------


class QueueIn(BaseModel):
    url: str | None = None
    page_html: str = Field(..., min_length=20)
    notes: str | None = None
    priority: bool = False  # if true, bypass batching and run synchronously
    # client-side hints; server-side parse can use these as fallbacks
    company: str | None = None
    role_title: str | None = None
    location: str | None = None


class QueueOut(BaseModel):
    job_id: str
    status: str
    batch_eta_s: int | None = None
    duplicate_of: str | None = None


class QueueListItem(BaseModel):
    id: str
    status: str
    company: str | None
    role_title: str | None
    url: str | None
    ats_score: int | None = None
    quality: str | None = None
    created_at: str


# ---------- routes ----------


@router.post("", response_model=QueueOut, dependencies=[Depends(require_api_key)])
async def enqueue(
    payload: QueueIn,
    background_tasks: BackgroundTasks,
    job_store: JobStore = Depends(get_job_store),
) -> QueueOut:
    settings = get_settings()
    store = qstore.get_store()
    await store.initialize()

    # Server-side parse is authoritative; client hints can fill gaps.
    parsed = parse_jd(
        url=payload.url,
        page_html=payload.page_html,
        hints={
            "company": payload.company,
            "role_title": payload.role_title,
            "location": payload.location,
        },
    )

    canonical = qstore.canonicalize_url(payload.url) if payload.url else None

    # Dedup: any non-terminal job on the same canonical URL.
    if canonical:
        existing = await store.find_active_by_canonical(canonical)
        if existing is not None:
            log.info("duplicate enqueue for %s -> %s", canonical, existing.id)
            return QueueOut(
                job_id=existing.id,
                status=existing.status,
                duplicate_of=existing.id,
            )

    # ---- Priority lane: do NOT touch the queue table; run sync via existing pipeline ----
    if payload.priority:
        job_input = JobInput(
            job_description=parsed.jd_text,
            questions=[],
            company=parsed.company,
            role_title=parsed.role_title,
            notes=payload.notes,
        )
        import uuid as _uuid

        job_id = str(_uuid.uuid4())
        job_store.create(job_id, job_input)
        background_tasks.add_task(_run_priority_job, job_id, job_input, job_store)
        return QueueOut(job_id=job_id, status="running", batch_eta_s=0)

    # ---- Batched lane ----
    queued = await store.insert_job(
        payload={
            "url": payload.url,
            "canonical_url": canonical,
            "role_title": parsed.role_title,
            "company": parsed.company,
            "location": parsed.location,
            "page_html": payload.page_html,
            "jd_text": parsed.jd_text,
            "notes": payload.notes,
            "priority": 0,
        }
    )
    stats = await qstore.flush_stats(store)
    eta = _batch_eta_seconds(stats, settings)
    log.info("queued job %s eta=%ds (pending=%d)", queued.id, eta, stats.pending_count)
    return QueueOut(job_id=queued.id, status="pending", batch_eta_s=eta)


@router.get("", response_model=list[QueueListItem], dependencies=[Depends(require_api_key)])
async def list_queue(limit: int = 50) -> list[QueueListItem]:
    store = qstore.get_store()
    await store.initialize()
    jobs = await store.list_jobs(limit=limit)
    return [_to_list_item(j) for j in jobs]


@router.get("/{job_id}", response_model=dict, dependencies=[Depends(require_api_key)])
async def get_queue_job(job_id: str) -> dict[str, Any]:
    store = qstore.get_store()
    await store.initialize()
    job = await store.get_job(job_id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="queue job not found")
    out: dict[str, Any] = job.model_dump()
    # Convenience: parse result_json if present
    if job.result_json:
        import json as _json

        try:
            out["result"] = _json.loads(job.result_json)
        except Exception:  # noqa: BLE001
            pass
    # Drop oversize fields from the default payload
    out.pop("page_html", None)
    out.pop("classifier_json", None)
    out.pop("bundle_json", None)
    return out


@router.post("/flush", dependencies=[Depends(require_api_key)])
async def force_flush() -> dict[str, Any]:
    """Manual flush — useful for testing and for the user to drain the queue on demand."""
    batch_id = await get_worker().flush_once()
    return {"batch_id": batch_id, "flushed": batch_id is not None}


# ---------- helpers ----------


def _batch_eta_seconds(stats: qstore.FlushStats, settings) -> int:
    """Estimate seconds until the next flush will fire."""
    if stats.pending_count + 1 >= settings.batch_flush_size:
        return settings.worker_tick_interval_s  # next tick
    remaining = max(0.0, settings.batch_flush_wait_s - stats.oldest_pending_age_s)
    return int(remaining)


def _to_list_item(job: qstore.QueueJob) -> QueueListItem:
    ats = None
    quality = None
    if job.result_json:
        import json as _json

        try:
            data = _json.loads(job.result_json)
            ats = data.get("ats_score")
            quality = data.get("quality")
        except Exception:  # noqa: BLE001
            pass
    return QueueListItem(
        id=job.id,
        status=job.status,
        company=job.company,
        role_title=job.role_title,
        url=job.url,
        ats_score=ats,
        quality=quality,
        created_at=job.created_at,
    )


async def _run_priority_job(job_id: str, payload: JobInput, store: JobStore) -> None:
    try:
        result = await asyncio.to_thread(run_pipeline, job_id, payload)
        store.update(job_id, result)
    except Exception as exc:  # noqa: BLE001
        log.exception("priority job %s failed", job_id)
        store.fail(job_id, str(exc))
