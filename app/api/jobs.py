"""In-memory job store.

Sufficient for a single-instance personal tool. If we ever scale beyond
one process, swap for a sqlite-backed store. Not before.
"""

from __future__ import annotations

import threading

from app.schemas import JobInput, JobResult


class JobStore:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._inputs: dict[str, JobInput] = {}
        self._results: dict[str, JobResult] = {}

    def create(self, job_id: str, payload: JobInput) -> None:
        with self._lock:
            self._inputs[job_id] = payload
            self._results[job_id] = JobResult(job_id=job_id, status="pending")

    def update(self, job_id: str, result: JobResult) -> None:
        with self._lock:
            self._results[job_id] = result

    def fail(self, job_id: str, error: str) -> None:
        with self._lock:
            current = self._results.get(job_id)
            if current is None:
                current = JobResult(job_id=job_id, status="failed", error=error)
            else:
                current = current.model_copy(update={"status": "failed", "error": error})
            self._results[job_id] = current

    def get(self, job_id: str) -> JobResult | None:
        with self._lock:
            return self._results.get(job_id)


_store_singleton = JobStore()


def get_job_store() -> JobStore:
    return _store_singleton
