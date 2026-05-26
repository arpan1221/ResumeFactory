"""Partial batch failure: first attempt errors → requeue; second attempt errors → degraded."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.queue import store as qstore
from app.queue.poller import Poller


@pytest.fixture
async def store(tmp_path: Path) -> qstore.QueueStore:
    s = qstore.QueueStore(db_path=tmp_path / "queue.db")
    await s.initialize()
    qstore.set_store_for_testing(s)
    yield s
    qstore.set_store_for_testing(None)


async def test_first_failure_requeues(store: qstore.QueueStore) -> None:
    job = await store.insert_job(
        payload={
            "url": "https://example.com/1",
            "canonical_url": "https://example.com/1",
            "jd_text": "JD",
        }
    )
    await store.update_job(job.id, status="batched", batch_id="b1", custom_id="job_x", attempt=0)
    job = await store.get_job(job.id)

    p = Poller(store=store)
    await p._handle_failed_result(job, "rate_limited")

    refreshed = await store.get_job(job.id)
    assert refreshed.status == "pending"
    assert refreshed.attempt == 1
    assert refreshed.batch_id is None  # cleared so it can re-batch fresh


async def test_second_failure_ships_degraded(store: qstore.QueueStore) -> None:
    job = await store.insert_job(
        payload={
            "url": "https://example.com/2",
            "canonical_url": "https://example.com/2",
            "jd_text": "JD",
        }
    )
    await store.update_job(job.id, status="batched", attempt=1)
    job = await store.get_job(job.id)

    p = Poller(store=store)
    await p._handle_failed_result(job, "still broken")

    refreshed = await store.get_job(job.id)
    assert refreshed.status == "failed"
    assert refreshed.result_json is not None
    import json as _json

    payload = _json.loads(refreshed.result_json)
    assert payload["quality"] == "degraded"
