"""HTTP routes.

The handlers are thin: validate input, enqueue work, return job_id. Real
work happens in app/generation/orchestrator.py.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status

from app.api.jobs import JobStore, get_job_store
from app.config import Settings, get_settings
from app.generation.orchestrator import run_pipeline
from app.schemas import JobInput, JobResult

log = logging.getLogger(__name__)
router = APIRouter()


def require_api_key(
    authorization: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> None:
    expected = f"Bearer {settings.resume_factory_key}"
    if authorization != expected:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Invalid API key")


@router.get("/healthz")
async def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/metadata", dependencies=[Depends(require_api_key)])
async def metadata(settings: Settings = Depends(get_settings)) -> dict:
    # Future: real corpus stats from LanceDB.
    return {
        "corpus_dir": str(settings.corpus_dir),
        "ats_pass_threshold": settings.ats_pass_threshold,
        "max_refinement_passes": settings.max_refinement_passes,
    }


@router.post(
    "/generate",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(require_api_key)],
)
async def generate(
    payload: JobInput,
    background_tasks: BackgroundTasks,
    store: JobStore = Depends(get_job_store),
) -> dict[str, str]:
    job_id = str(uuid.uuid4())
    store.create(job_id, payload)
    background_tasks.add_task(_run_job, job_id, payload, store)
    log.info("queued job %s for role=%s company=%s", job_id, payload.role_title, payload.company)
    return {"job_id": job_id}


@router.get("/jobs/{job_id}", dependencies=[Depends(require_api_key)])
async def get_job(job_id: str, store: JobStore = Depends(get_job_store)) -> JobResult:
    result = store.get(job_id)
    if result is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="job not found")
    return result


async def _run_job(job_id: str, payload: JobInput, store: JobStore) -> None:
    """Background task: run the pipeline, persist result."""
    try:
        result = await asyncio.to_thread(run_pipeline, job_id, payload)
        store.update(job_id, result)
    except Exception as exc:  # noqa: BLE001
        log.exception("job %s failed", job_id)
        store.fail(job_id, str(exc))
