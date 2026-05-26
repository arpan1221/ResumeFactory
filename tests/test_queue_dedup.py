"""Dedup: a second enqueue for the same canonical URL returns the existing job."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.queue import store as qstore


@pytest.fixture
def fresh_store(tmp_path: Path) -> qstore.QueueStore:
    s = qstore.QueueStore(db_path=tmp_path / "queue.db")
    qstore.set_store_for_testing(s)
    yield s
    qstore.set_store_for_testing(None)


async def test_canonicalize_strips_query_and_fragment() -> None:
    raw = "https://www.linkedin.com/jobs/view/12345/?refId=abc&trk=public_jobs#section"
    assert (
        qstore.canonicalize_url(raw) == "https://www.linkedin.com/jobs/view/12345/"
    )


async def test_insert_and_dedup_lookup(fresh_store: qstore.QueueStore) -> None:
    await fresh_store.initialize()
    canonical = "https://www.linkedin.com/jobs/view/9001/"
    job = await fresh_store.insert_job(
        payload={
            "url": canonical + "?utm=x",
            "canonical_url": canonical,
            "jd_text": "We need a Founding AI Engineer with 5+ years experience.",
            "company": "TestCorp",
            "role_title": "Founding AI Engineer",
        }
    )
    found = await fresh_store.find_active_by_canonical(canonical)
    assert found is not None
    assert found.id == job.id


async def test_terminal_jobs_do_not_block_new_enqueue(fresh_store: qstore.QueueStore) -> None:
    await fresh_store.initialize()
    canonical = "https://boards.greenhouse.io/acme/jobs/42"
    j1 = await fresh_store.insert_job(
        payload={"url": canonical, "canonical_url": canonical, "jd_text": "..."}
    )
    await fresh_store.update_job(j1.id, status="failed", error="just because")
    # 'failed' is terminal-and-non-reusable: a fresh enqueue should be allowed
    found = await fresh_store.find_active_by_canonical(canonical)
    assert found is None
