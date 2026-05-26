"""Batch poller: walks open batches, fans completed drafts into the pipeline tail.

When Anthropic reports a batch ended, for each per-request result:
  - succeeded → parse the draft, hydrate ClassifierOutput + RetrievalBundle
    from the queue row, run `run_post_generation`, persist JobResult.
  - errored / expired → if attempt < 2, requeue (`status='pending', attempt+=1`).
    Else mark `quality: degraded` with the error attached.
"""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.agents import _client as anthropic_client
from app.agents import resume_generator
from app.config import get_settings
from app.errors import FactCheckHardFail
from app.generation.orchestrator import run_post_generation
from app.notifications import email as email_notify
from app.queue import store as qstore
from app.queue.worker import _job_to_payload
from app.schemas import ClassifierOutput, JobResult, RetrievalBundle

log = logging.getLogger(__name__)


class Poller:
    def __init__(self, store: qstore.QueueStore | None = None) -> None:
        self._store = store or qstore.get_store()
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    async def start(self) -> None:
        await self._store.initialize()
        self._task = asyncio.create_task(self._run(), name="queue-poller")
        log.info("queue poller started")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None
        log.info("queue poller stopped")

    async def _run(self) -> None:
        settings = get_settings()
        while not self._stop.is_set():
            try:
                await self.poll_once()
            except Exception:  # noqa: BLE001
                log.exception("poller tick failed")
            try:
                await asyncio.wait_for(
                    self._stop.wait(), timeout=settings.batch_poll_interval_s
                )
            except TimeoutError:
                continue

    async def poll_once(self) -> None:
        batches = await self._store.list_open_batches()
        if not batches:
            return
        for batch in batches:
            if not batch.anthropic_batch_id:
                continue
            try:
                anthropic_batch = await asyncio.to_thread(
                    anthropic_client.retrieve_batch, batch.anthropic_batch_id
                )
            except Exception as exc:  # noqa: BLE001
                log.exception("retrieve_batch failed for %s: %s", batch.id, exc)
                continue
            status = getattr(anthropic_batch, "processing_status", None)
            if status in ("in_progress",):
                continue
            if status == "ended":
                await self._handle_completed(batch, anthropic_batch)
            elif status in ("canceled", "expired"):
                log.warning("batch %s status=%s; marking jobs stuck", batch.id, status)
                await self._store.update_batch(
                    batch.id, status="failed", error=f"anthropic_status={status}"
                )
                for job in await self._store.jobs_for_batch(batch.id):
                    await self._store.update_job(job.id, status="stuck", error=str(status))

    async def _handle_completed(self, batch: qstore.Batch, anthropic_batch: Any) -> None:
        log.info("batch %s ended; processing results", batch.id)
        # Index jobs by custom_id for fast lookup.
        jobs = await self._store.jobs_for_batch(batch.id)
        by_custom = {j.custom_id: j for j in jobs if j.custom_id}

        total_cost = 0.0
        try:
            results_iter = await asyncio.to_thread(
                lambda: list(anthropic_client.iter_batch_results(anthropic_batch.id))
            )
        except Exception as exc:  # noqa: BLE001
            log.exception("iter_batch_results failed for %s: %s", batch.id, exc)
            await self._store.update_batch(
                batch.id, status="failed", error=f"results_unavailable: {exc}"
            )
            return

        # Fan out: each surviving job's post-generation tail (~60-90s of
        # Anthropic calls + LaTeX compile) runs concurrently via to_thread,
        # so a batch of N jobs no longer takes N * 90s end-to-end. The
        # asyncio.to_thread inside _finish_job means each job gets its own
        # worker thread; Anthropic's per-org rate limit caps real parallelism.
        async def _one(job: qstore.QueueJob, outcome: Any) -> float:
            outcome_type = getattr(outcome, "type", None)
            try:
                if outcome_type == "succeeded":
                    return await self._finish_job(job, outcome.message)
                err = _result_error_text(outcome)
                await self._handle_failed_result(job, err)
                return 0.0
            except Exception as exc:  # noqa: BLE001
                log.exception("job %s post-batch failed: %s", job.id, exc)
                await self._store.update_job(job.id, status="failed", error=str(exc))
                return 0.0

        coros = []
        for entry in results_iter:
            job = by_custom.get(getattr(entry, "custom_id", None))
            if job is None:
                log.warning("unknown custom_id %s in batch %s", entry.custom_id, batch.id)
                continue
            coros.append(_one(job, getattr(entry, "result", None)))
        if coros:
            costs = await asyncio.gather(*coros, return_exceptions=False)
            total_cost = sum(costs)

        await self._store.update_batch(
            batch.id,
            status="ended",
            completed_at=datetime.now(UTC).isoformat(),
            cost_usd=total_cost,
        )

        # Phase 17: one digest per batch. Pulls final job state from the
        # store (rather than reusing `jobs` above) so we report the
        # post-pipeline statuses, not the pre-fan-out ones.
        await _send_batch_digest(batch.id, self._store)

    async def _finish_job(self, job: qstore.QueueJob, message: Any) -> float:
        """Run the pipeline tail for one job; return its estimated cost."""
        if not job.classifier_json or not job.bundle_json:
            raise RuntimeError(f"job {job.id} missing classifier/bundle snapshots")

        await self._store.update_job(job.id, status="running")

        # Parse Anthropic message into our types.
        raw_text = "\n".join(
            getattr(b, "text", "") for b in message.content if getattr(b, "type", None) == "text"
        )
        draft = resume_generator.parse_resume_response(raw_text)

        cls = ClassifierOutput.model_validate_json(job.classifier_json)
        bundle = RetrievalBundle.model_validate_json(job.bundle_json)
        payload = _job_to_payload(job)

        # Run the rest of the pipeline in a thread (it's sync).
        try:
            result: JobResult = await asyncio.to_thread(
                run_post_generation,
                job_id=job.id,
                payload=payload,
                cls=cls,
                bundle=bundle,
                resume=draft,
            )
        except FactCheckHardFail as exc:
            await self._store.update_job(
                job.id,
                status="failed",
                error=f"fact_check_hard_fail: {exc}",
            )
            return _estimate_message_cost(message)

        cost_for_resume_draft = _estimate_message_cost(message)
        _write_cost_report(job.id, cost_for_resume_draft, result)

        await self._store.update_job(
            job.id,
            status="complete",
            result_json=result.model_dump_json(),
            cost_usd=cost_for_resume_draft,
        )
        return cost_for_resume_draft

    async def _handle_failed_result(self, job: qstore.QueueJob, err: str) -> None:
        if job.attempt + 1 < 2:
            log.warning("job %s errored (%s); requeuing for second attempt", job.id, err)
            await self._store.update_job(
                job.id,
                status="pending",
                batch_id=None,
                custom_id=None,
                attempt=job.attempt + 1,
                error=err,
            )
            return
        # Already attempted twice; ship as degraded.
        log.warning("job %s errored twice; marking degraded", job.id)
        degraded = JobResult(
            job_id=job.id,
            status="failed",
            quality="degraded",
            error=err,
        )
        await self._store.update_job(
            job.id,
            status="failed",
            result_json=degraded.model_dump_json(),
            error=err,
        )


# ---------- helpers ----------


def _result_error_text(outcome: Any) -> str:
    """Best-effort error string from a batch result entry."""
    if outcome is None:
        return "unknown_error"
    err = getattr(outcome, "error", None)
    if err is None:
        return getattr(outcome, "type", "unknown")
    msg = getattr(err, "message", None) or getattr(err, "error", None) or repr(err)
    return str(msg)


def _estimate_message_cost(message: Any) -> float:
    usage = getattr(message, "usage", None)
    if usage is None:
        return 0.0
    cost = anthropic_client.estimate_cost(usage)
    # Batches get a 50% discount on the API side; reflect that in the report.
    return cost * 0.5


def _write_cost_report(job_id: str, draft_cost_usd: float, result: JobResult) -> None:
    """Append per-job cost report alongside the artifacts."""
    settings = get_settings()
    artifacts_dir = settings.output_dir / job_id
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    path = artifacts_dir / "cost.json"
    report = {
        "job_id": job_id,
        "resume_draft_cost_usd": round(draft_cost_usd, 5),
        "ats_score": result.ats_score,
        "refinement_passes": result.refinement_passes,
        "quality": result.quality,
    }
    Path(path).write_text(json.dumps(report, indent=2))


async def _send_batch_digest(batch_id: str, store: qstore.QueueStore) -> None:
    """Build per-batch digest rows from the store and hand off to email.

    Never raises — email failures are logged but mustn't block the batch
    from being marked ended.
    """
    try:
        jobs = await store.jobs_for_batch(batch_id)
        rows = [_row_from_job(j) for j in jobs]
        await asyncio.to_thread(
            email_notify.notify_batch_complete, batch_id=batch_id, rows=rows
        )
    except Exception:  # noqa: BLE001
        log.exception("digest dispatch failed for batch %s; ignoring", batch_id)


def _row_from_job(job: qstore.QueueJob) -> email_notify.DigestRow:
    ats: int | None = None
    quality: str | None = None
    if job.result_json:
        try:
            data = json.loads(job.result_json)
            ats = data.get("ats_score")
            quality = data.get("quality")
        except Exception:  # noqa: BLE001
            pass
    return email_notify.DigestRow(
        job_id=job.id,
        company=job.company,
        role_title=job.role_title,
        status=job.status,
        quality=quality,
        ats_score=ats,
        error=job.error,
    )


_poller: Poller | None = None


def get_poller() -> Poller:
    global _poller
    if _poller is None:
        _poller = Poller()
    return _poller
