"""HTTP routes.

The handlers are thin: validate input, enqueue work, return job_id. Real
work happens in app/generation/orchestrator.py.
"""

from __future__ import annotations

import asyncio
import logging
import re
import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, status
from fastapi.responses import FileResponse, StreamingResponse

from app import events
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


_UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")
_ARTIFACT_ALLOWLIST = frozenset(
    {"resume.tex", "resume.pdf", "cover_letter.tex", "cover_letter.pdf",
     "answers.json", "bundle.zip", "metadata.json"}
)


@router.get("/jobs/{job_id}/events", dependencies=[Depends(require_api_key)])
async def stream_events(job_id: str) -> StreamingResponse:
    """SSE stream of per-stage pipeline events for the live run view.

    Replays history, then yields live events until a terminal stage. The
    connection ends after `complete` or `failed` is emitted.

    Registered before the catch-all /{filename} route so it isn't shadowed.
    """
    import json as _json
    from collections.abc import AsyncIterator

    async def gen() -> AsyncIterator[str]:
        async for event in events.subscribe(job_id):
            yield f"data: {_json.dumps(event, default=str)}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "cache-control": "no-cache",
            "x-accel-buffering": "no",  # disable nginx/render buffering
        },
    )


@router.get("/jobs/{job_id}/{filename}", dependencies=[Depends(require_api_key)])
async def get_artifact(
    job_id: str,
    filename: str,
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve a generated artifact file. Job_id must be a UUID; filename must
    be in the allowlist — no traversal, no log files, no leaking other jobs.

    Sets Content-Disposition so downloads land as
    RESUME_GANESH_ARPAN_NOOKALA_<COMPANY>.pdf instead of resume.pdf.
    """
    if not _UUID_RE.match(job_id):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="invalid job_id")
    if filename not in _ARTIFACT_ALLOWLIST:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="artifact not allowed")
    path = settings.output_dir / job_id / filename
    if not path.exists() or not path.is_file():
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="artifact not found")
    download_name = _download_filename(path, settings.output_dir / job_id / "metadata.json")
    return FileResponse(path, filename=download_name)


_FILENAME_PREFIXES = {
    "resume.pdf":        "RESUME_GANESH_ARPAN_NOOKALA",
    "resume.tex":        "RESUME_GANESH_ARPAN_NOOKALA",
    "cover_letter.pdf":  "COVER_GANESH_ARPAN_NOOKALA",
    "cover_letter.tex":  "COVER_GANESH_ARPAN_NOOKALA",
    "answers.json":      "ANSWERS_GANESH_ARPAN_NOOKALA",
    "bundle.zip":        "BUNDLE_GANESH_ARPAN_NOOKALA",
}


def _download_filename(path: Path, metadata_path: Path) -> str:
    """Build the user-facing download filename per the project's convention."""
    import json as _json

    name = path.name
    prefix = _FILENAME_PREFIXES.get(name)
    if not prefix:
        return name
    company_slug = "UNKNOWN"
    try:
        if metadata_path.exists():
            md = _json.loads(metadata_path.read_text(encoding="utf-8"))
            raw = md.get("company") or md.get("classifier", {}).get("company") or ""
            company_slug = _slug(raw) or "UNKNOWN"
    except Exception:  # noqa: BLE001
        pass
    return f"{prefix}_{company_slug}{path.suffix}"


def _slug(s: str) -> str:
    """Conservative slug: uppercase, alnum + underscore only."""
    out = []
    for ch in s.upper():
        if ch.isalnum():
            out.append(ch)
        elif ch in (" ", "-", "_", ".", "/"):
            if out and out[-1] != "_":
                out.append("_")
    return "".join(out).strip("_")


async def _run_job(job_id: str, payload: JobInput, store: JobStore) -> None:
    """Background task: run the pipeline, persist result."""
    try:
        result = await asyncio.to_thread(run_pipeline, job_id, payload)
        store.update(job_id, result)
    except Exception as exc:  # noqa: BLE001
        log.exception("job %s failed", job_id)
        events.publish(job_id, "failed", f"{type(exc).__name__}: {exc}")
        store.fail(job_id, str(exc))
