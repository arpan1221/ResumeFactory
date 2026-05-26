"""Queue worker: flushes pending jobs into Anthropic Message Batches.

Loop:
  - every `worker_tick_interval_s`, check pending stats
  - if pending_count >= N or oldest_pending_age >= T, flush
  - flush = classify + retrieve per job, build batch requests, submit batch

Submission failures back off (1m / 5m / 25m) and after 3 attempts the
batch is marked failed, its jobs go to status='stuck' for manual retry.
"""

from __future__ import annotations

import asyncio
import logging

from app.agents import _client as anthropic_client
from app.agents import classifier, resume_generator
from app.config import get_settings
from app.queue import store as qstore
from app.queue.parser import parse as parse_jd
from app.retrieval import retriever
from app.schemas import ClassifierOutput, JobInput, RetrievalBundle

log = logging.getLogger(__name__)

_BACKOFF_SCHEDULE_S = (60, 300, 1500)


class Worker:
    """Owns the asyncio task that flushes batches."""

    def __init__(self, store: qstore.QueueStore | None = None) -> None:
        self._store = store or qstore.get_store()
        self._task: asyncio.Task | None = None
        self._stop = asyncio.Event()

    async def start(self) -> None:
        await self._store.initialize()
        self._task = asyncio.create_task(self._run(), name="queue-worker")
        log.info("queue worker started")

    async def stop(self) -> None:
        self._stop.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass
            self._task = None
        log.info("queue worker stopped")

    async def _run(self) -> None:
        settings = get_settings()
        while not self._stop.is_set():
            try:
                stats = await qstore.flush_stats(self._store)
                if self._should_flush(stats, settings):
                    await self.flush_once()
            except Exception:  # noqa: BLE001
                log.exception("worker tick failed")
            try:
                await asyncio.wait_for(
                    self._stop.wait(), timeout=settings.worker_tick_interval_s
                )
            except TimeoutError:
                continue

    @staticmethod
    def _should_flush(stats: qstore.FlushStats, settings) -> bool:
        if stats.pending_count == 0:
            return False
        if stats.pending_count >= settings.batch_flush_size:
            return True
        if stats.oldest_pending_age_s >= settings.batch_flush_wait_s:
            return True
        return False

    async def flush_once(self) -> str | None:
        """Run one flush cycle. Returns the internal batch_id or None if nothing to flush."""
        pending = [j for j in await self._store.list_pending() if j.priority == 0]
        if not pending:
            return None

        log.info("flushing %d pending jobs into a batch", len(pending))

        # Pre-batch: classify + retrieve per job. These are CPU/sync; offload.
        prepared = []
        for job in pending:
            try:
                cls, bundle = await asyncio.to_thread(_prepare_job, job)
            except Exception as exc:  # noqa: BLE001
                log.exception("job %s prep failed: %s", job.id, exc)
                await self._store.update_job(
                    job.id, status="failed", error=f"prep_failed: {exc}"
                )
                continue
            prepared.append((job, cls, bundle))

        if not prepared:
            log.info("no jobs survived prep; nothing to submit")
            return None

        batch = await self._store.insert_batch(job_count=len(prepared))

        # Build the Anthropic request list and persist per-job state.
        anthropic_requests = []
        for job, cls, bundle in prepared:
            custom_id = f"job_{job.id.replace('-', '')}"
            params = resume_generator.build_batch_params(
                payload=_job_to_payload(job), classifier_output=cls, bundle=bundle
            )
            anthropic_requests.append({"custom_id": custom_id, "params": params})
            await self._store.update_job(
                job.id,
                status="batched",
                batch_id=batch.id,
                custom_id=custom_id,
                classifier_json=cls.model_dump_json(),
                bundle_json=bundle.model_dump_json(),
            )

        # Submit with exponential backoff.
        submitted = await self._submit_with_backoff(anthropic_requests)
        if submitted is None:
            log.error("batch %s submission exhausted retries", batch.id)
            await self._store.update_batch(
                batch.id, status="failed", error="submit_exhausted"
            )
            # Surface the jobs as stuck so the user can retry.
            for job, _, _ in prepared:
                await self._store.update_job(job.id, status="stuck", error="batch_submit_failed")
            return batch.id

        await self._store.update_batch(
            batch.id, anthropic_batch_id=submitted.id, status="in_progress"
        )
        log.info("batch %s submitted as %s", batch.id, submitted.id)
        return batch.id

    async def _submit_with_backoff(self, requests: list[dict]):
        for attempt, wait_s in enumerate(_BACKOFF_SCHEDULE_S):
            try:
                return await asyncio.to_thread(anthropic_client.submit_batch, requests)
            except Exception as exc:  # noqa: BLE001
                log.warning(
                    "batch submit attempt %d/%d failed: %s",
                    attempt + 1,
                    len(_BACKOFF_SCHEDULE_S),
                    exc,
                )
                if attempt + 1 == len(_BACKOFF_SCHEDULE_S):
                    return None
                await asyncio.sleep(wait_s)
        return None


# ---------- helpers ----------


def _job_to_payload(job: qstore.QueueJob) -> JobInput:
    """Convert a queue row back into the JobInput the pipeline expects."""
    return JobInput(
        job_description=job.jd_text or "",
        questions=[],  # questions are added later via workspace UI
        company=job.company,
        role_title=job.role_title,
        notes=job.notes,
    )


def _prepare_job(job: qstore.QueueJob) -> tuple[ClassifierOutput, RetrievalBundle]:
    """Run classifier + retrieval for one queued job. Sync."""
    if not job.jd_text:
        # Server parses HTML before pipelining; if absent, parse now from page_html.
        if not job.page_html:
            raise ValueError(f"job {job.id} has no jd_text or page_html")
        parsed = parse_jd(url=job.url, page_html=job.page_html)
        jd_text = parsed.jd_text
    else:
        jd_text = job.jd_text

    cls = classifier.classify(jd_text, notes=job.notes)
    bundle = retriever.retrieve(cls, jd_text)
    return cls, bundle


# ---------- module singleton ----------

_worker: Worker | None = None


def get_worker() -> Worker:
    global _worker
    if _worker is None:
        _worker = Worker()
    return _worker
