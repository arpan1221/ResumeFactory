"""Worker flush triggers: N=8 jobs OR T=20min elapsed."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.config import get_settings
from app.queue import store as qstore
from app.queue.worker import Worker


@pytest.fixture
async def store(tmp_path: Path) -> qstore.QueueStore:
    s = qstore.QueueStore(db_path=tmp_path / "queue.db")
    await s.initialize()
    qstore.set_store_for_testing(s)
    yield s
    qstore.set_store_for_testing(None)


async def _seed_pending(store: qstore.QueueStore, count: int, oldest_age_s: int = 0) -> None:
    for i in range(count):
        await store.insert_job(
            payload={
                "url": f"https://example.com/jobs/{i}",
                "canonical_url": f"https://example.com/jobs/{i}",
                "jd_text": "We need a senior AI engineer with strong Python and LLM production experience.",
                "company": "X",
                "role_title": "Y",
            }
        )
    if oldest_age_s and count:
        # Backdate the oldest row so flush_stats reports the right age.
        async with store._connect() as db:
            past = (datetime.now(UTC) - timedelta(seconds=oldest_age_s)).isoformat()
            await db.execute(
                "UPDATE queue_jobs SET created_at = ? WHERE id = (SELECT id FROM queue_jobs LIMIT 1)",
                (past,),
            )
            await db.commit()


async def test_flush_triggers_on_size_threshold(store: qstore.QueueStore) -> None:
    settings = get_settings()
    await _seed_pending(store, count=settings.batch_flush_size)
    stats = await qstore.flush_stats(store)
    assert Worker._should_flush(stats, settings) is True


async def test_flush_does_not_trigger_below_threshold(store: qstore.QueueStore) -> None:
    settings = get_settings()
    await _seed_pending(store, count=2, oldest_age_s=10)
    stats = await qstore.flush_stats(store)
    assert Worker._should_flush(stats, settings) is False


async def test_flush_triggers_on_age_threshold(store: qstore.QueueStore) -> None:
    settings = get_settings()
    await _seed_pending(store, count=2, oldest_age_s=settings.batch_flush_wait_s + 10)
    stats = await qstore.flush_stats(store)
    assert Worker._should_flush(stats, settings) is True


async def test_no_flush_when_empty(store: qstore.QueueStore) -> None:
    settings = get_settings()
    stats = await qstore.flush_stats(store)
    assert Worker._should_flush(stats, settings) is False


async def test_flush_once_submits_batch_and_marks_jobs(
    store: qstore.QueueStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pending(store, count=3)

    # Stub the per-job prep (classifier + retrieval) — those would hit the network.
    from app.schemas import (
        Archetype,
        ClassifierOutput,
        RetrievalBundle,
    )

    fake_cls = ClassifierOutput(
        archetype=Archetype.GENERAL_AI_ENG,
        confidence=0.9,
        role_title="X",
        company="Y",
        keywords=[],
        seniority="mid",
    )
    fake_bundle = RetrievalBundle(template="\\documentclass{article}\\begin{document}\\end{document}")

    monkeypatch.setattr(
        "app.queue.worker._prepare_job", lambda job: (fake_cls, fake_bundle)
    )

    # Stub the resume_generator request builder — avoid loading prompts/template.
    monkeypatch.setattr(
        "app.queue.worker.resume_generator.build_batch_params",
        lambda payload, classifier_output, bundle: {
            "model": "claude-sonnet-4-6",
            "max_tokens": 8192,
            "temperature": 0.3,
            "messages": [{"role": "user", "content": "x"}],
            "system": "y",
        },
    )

    # Stub Anthropic batch submission.
    fake_batch = MagicMock(id="msgbatch_test_xyz", processing_status="in_progress")
    submit_mock = MagicMock(return_value=fake_batch)
    monkeypatch.setattr("app.queue.worker.anthropic_client.submit_batch", submit_mock)

    w = Worker(store=store)
    batch_internal_id = await w.flush_once()
    assert batch_internal_id is not None

    submit_mock.assert_called_once()
    requests_arg = submit_mock.call_args.args[0]
    assert len(requests_arg) == 3
    # Each request has a custom_id and params
    for r in requests_arg:
        assert r["custom_id"].startswith("job_")
        assert "params" in r

    jobs = await store.list_jobs()
    assert all(j.status == "batched" for j in jobs)
    assert all(j.batch_id == batch_internal_id for j in jobs)


async def test_flush_handles_anthropic_submit_failure(
    store: qstore.QueueStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    await _seed_pending(store, count=2)

    from app.schemas import Archetype, ClassifierOutput, RetrievalBundle

    fake_cls = ClassifierOutput(
        archetype=Archetype.GENERAL_AI_ENG,
        confidence=0.9,
        role_title="X",
        company="Y",
        keywords=[],
        seniority="mid",
    )
    monkeypatch.setattr(
        "app.queue.worker._prepare_job", lambda job: (fake_cls, RetrievalBundle(template=""))
    )
    monkeypatch.setattr(
        "app.queue.worker.resume_generator.build_batch_params",
        lambda **kw: {"model": "x", "max_tokens": 1, "temperature": 0.0, "messages": []},
    )

    def boom(_):
        raise RuntimeError("anthropic down")

    monkeypatch.setattr("app.queue.worker.anthropic_client.submit_batch", boom)
    # Skip the long real sleeps between backoff attempts.
    monkeypatch.setattr("app.queue.worker.asyncio.sleep", AsyncMock())

    w = Worker(store=store)
    await w.flush_once()

    jobs = await store.list_jobs()
    assert all(j.status == "stuck" for j in jobs)
