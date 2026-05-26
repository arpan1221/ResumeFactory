"""Phase 17 — email digest rendering, SMTP gating, poller wiring."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from app.config import get_settings
from app.notifications import email as email_notify
from app.queue import store as qstore

ROWS = [
    email_notify.DigestRow(
        job_id="job-1",
        company="Acme",
        role_title="Founding AI Engineer",
        status="complete",
        quality="good",
        ats_score=92,
    ),
    email_notify.DigestRow(
        job_id="job-2",
        company="Globex",
        role_title="MLOps Engineer",
        status="failed",
        quality="degraded",
        ats_score=None,
        error="ran out of corpus support",
    ),
]


# ---------- rendering ----------


def test_render_text_lists_each_row() -> None:
    settings = get_settings()
    txt = email_notify._render_text("b-123", ROWS, settings)
    assert "Acme" in txt
    assert "Founding AI Engineer" in txt
    assert "ATS 92" in txt
    assert "Globex" in txt
    assert "[degraded]" in txt
    assert "ran out of corpus support" in txt
    # Workspace URL uses the public base.
    assert "/jobs/job-1" in txt
    assert "/jobs/job-2" in txt


def test_render_html_escapes_user_strings() -> None:
    row = email_notify.DigestRow(
        job_id="j",
        company="<script>alert(1)</script>",
        role_title="Eng & DevOps",
        status="complete",
        quality="good",
        ats_score=80,
    )
    html = email_notify._render_html("b-x", [row], get_settings())
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "Eng &amp; DevOps" in html


def test_subject_flags_failures() -> None:
    sub_all_good = email_notify._subject("abc-123", [ROWS[0]])
    sub_with_fail = email_notify._subject("abc-123", ROWS)
    assert "1 resumes ready" in sub_all_good
    assert "need review" in sub_with_fail


# ---------- SMTP gating ----------


def test_skip_when_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    """No smtp_host -> notify returns False without attempting send."""
    monkeypatch.setenv("SMTP_HOST", "")
    monkeypatch.setenv("NOTIFY_EMAIL", "")
    get_settings.cache_clear()

    with patch("app.notifications.email.smtplib.SMTP") as smtp_cls:
        delivered = email_notify.notify_batch_complete(batch_id="b1", rows=ROWS)
        assert delivered is False
        smtp_cls.assert_not_called()


def test_sends_when_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_PORT", "587")
    monkeypatch.setenv("SMTP_USER", "user")
    monkeypatch.setenv("SMTP_PASSWORD", "pw")
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    get_settings.cache_clear()

    smtp_instance = MagicMock()
    smtp_cls = MagicMock(return_value=smtp_instance)
    smtp_instance.__enter__ = MagicMock(return_value=smtp_instance)
    smtp_instance.__exit__ = MagicMock(return_value=False)

    with patch("app.notifications.email.smtplib.SMTP", smtp_cls):
        delivered = email_notify.notify_batch_complete(batch_id="b1", rows=ROWS)

    assert delivered is True
    smtp_cls.assert_called_once_with("smtp.example.com", 587, timeout=15)
    smtp_instance.starttls.assert_called_once()
    smtp_instance.login.assert_called_once_with("user", "pw")
    smtp_instance.send_message.assert_called_once()


def test_send_failure_does_not_raise(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("NOTIFY_EMAIL", "me@example.com")
    get_settings.cache_clear()

    with patch("app.notifications.email.smtplib.SMTP", side_effect=ConnectionRefusedError):
        # Should swallow and return False, never raise.
        assert email_notify.notify_batch_complete(batch_id="b1", rows=ROWS) is False


# ---------- poller wiring ----------


@pytest.fixture
async def store(tmp_path: Path) -> qstore.QueueStore:
    s = qstore.QueueStore(db_path=tmp_path / "queue.db")
    await s.initialize()
    qstore.set_store_for_testing(s)
    yield s
    qstore.set_store_for_testing(None)


async def test_send_batch_digest_collects_rows(
    store: qstore.QueueStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.queue import poller as poller_mod

    # Seed two completed jobs in the same batch.
    j1 = await store.insert_job(
        payload={
            "url": "https://x.test/1",
            "canonical_url": "https://x.test/1",
            "jd_text": "JD content " * 10,
            "company": "Acme",
            "role_title": "Eng",
        }
    )
    j2 = await store.insert_job(
        payload={
            "url": "https://x.test/2",
            "canonical_url": "https://x.test/2",
            "jd_text": "JD content " * 10,
            "company": "Globex",
            "role_title": "MLOps",
        }
    )
    await store.update_job(
        j1.id,
        status="complete",
        batch_id="batch-x",
        result_json='{"ats_score": 90, "quality": "good"}',
    )
    await store.update_job(
        j2.id,
        status="failed",
        batch_id="batch-x",
        result_json='{"quality": "degraded"}',
        error="boom",
    )

    captured: dict = {}

    def fake_notify(**kwargs):
        captured.update(kwargs)
        return True

    monkeypatch.setattr(
        poller_mod.email_notify, "notify_batch_complete", fake_notify
    )

    await poller_mod._send_batch_digest("batch-x", store)

    assert captured["batch_id"] == "batch-x"
    rows = captured["rows"]
    assert len(rows) == 2
    by_company = {r.company: r for r in rows}
    assert by_company["Acme"].ats_score == 90
    assert by_company["Acme"].quality == "good"
    assert by_company["Globex"].status == "failed"
    assert by_company["Globex"].quality == "degraded"
    assert by_company["Globex"].error == "boom"
