"""Email digest after a batch flush.

One email per batch. Lists every job in the batch with company, role, ATS
score, quality flag, and a link to the workspace detail page. Plain-text
fallback + HTML view in the same multipart message.

Silently no-ops when SMTP isn't configured — we don't fail a job because
an email failed.
"""

from __future__ import annotations

import logging
import smtplib
from collections.abc import Iterable
from dataclasses import dataclass
from email.message import EmailMessage

from app.config import Settings, get_settings

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class DigestRow:
    """One row in the batch digest — denormalized from the queue_jobs table."""

    job_id: str
    company: str | None
    role_title: str | None
    status: str  # complete | failed | stuck
    quality: str | None
    ats_score: int | None
    error: str | None = None


def is_configured(settings: Settings | None = None) -> bool:
    s = settings or get_settings()
    return bool(s.smtp_host and s.notify_email)


def notify_batch_complete(
    *,
    batch_id: str,
    rows: Iterable[DigestRow],
    settings: Settings | None = None,
) -> bool:
    """Send the digest. Returns True if delivered, False if skipped or failed.

    Never raises — caller should always continue regardless of the result.
    """
    s = settings or get_settings()
    rows = list(rows)
    if not rows:
        log.info("notify_batch_complete: no rows; skipping")
        return False
    if not is_configured(s):
        log.info("notify_batch_complete: SMTP not configured; skipping")
        return False

    try:
        msg = _build_message(batch_id=batch_id, rows=rows, settings=s)
        _send(msg, s)
        log.info("digest emailed for batch %s (%d rows) -> %s", batch_id, len(rows), s.notify_email)
        return True
    except Exception:  # noqa: BLE001
        log.exception("digest email failed for batch %s; continuing", batch_id)
        return False


# ---------- rendering ----------


def _build_message(*, batch_id: str, rows: list[DigestRow], settings: Settings) -> EmailMessage:
    msg = EmailMessage()
    msg["Subject"] = _subject(batch_id, rows)
    msg["From"] = settings.smtp_from or settings.smtp_user or settings.notify_email
    msg["To"] = settings.notify_email
    msg.set_content(_render_text(batch_id, rows, settings))
    msg.add_alternative(_render_html(batch_id, rows, settings), subtype="html")
    return msg


def _subject(batch_id: str, rows: list[DigestRow]) -> str:
    n = len(rows)
    fails = sum(1 for r in rows if r.status != "complete" or r.quality == "degraded")
    short = batch_id.split("-")[0]
    if fails:
        return f"Resume Factory: {n} resumes ready ({fails} need review) [{short}]"
    return f"Resume Factory: {n} resumes ready [{short}]"


def _render_text(batch_id: str, rows: list[DigestRow], settings: Settings) -> str:
    lines = [
        f"Batch {batch_id} complete — {len(rows)} jobs.",
        "",
    ]
    for r in rows:
        ats = f"ATS {r.ats_score}" if r.ats_score is not None else "ATS —"
        quality = f" [{r.quality}]" if r.quality and r.quality != "good" else ""
        company = r.company or "(unknown company)"
        role = r.role_title or "(unknown role)"
        link = _workspace_url(settings, r.job_id)
        lines.append(f"  • {company} — {role}")
        lines.append(f"    {r.status} · {ats}{quality}")
        if r.error:
            lines.append(f"    error: {r.error}")
        lines.append(f"    {link}")
        lines.append("")
    lines.append("— Resume Factory")
    return "\n".join(lines)


def _render_html(batch_id: str, rows: list[DigestRow], settings: Settings) -> str:
    items = []
    for r in rows:
        ats = f"ATS {r.ats_score}" if r.ats_score is not None else "ATS —"
        quality_tag = ""
        if r.quality and r.quality != "good":
            quality_tag = (
                f' <span style="background:#fee;color:#900;padding:1px 6px;'
                f'border-radius:3px;font-size:11px">{_escape(r.quality)}</span>'
            )
        company = _escape(r.company or "(unknown company)")
        role = _escape(r.role_title or "(unknown role)")
        link = _escape(_workspace_url(settings, r.job_id))
        err_html = (
            f'<div style="color:#900;font-size:12px;margin-top:4px">'
            f"error: {_escape(r.error)}</div>"
            if r.error
            else ""
        )
        items.append(
            f'<li style="margin-bottom:14px">'
            f'<div><a href="{link}" style="color:#004f90;text-decoration:none">'
            f"<strong>{company}</strong> — {role}</a></div>"
            f'<div style="color:#555;font-size:13px;margin-top:2px">'
            f"{_escape(r.status)} · {ats}{quality_tag}</div>"
            f"{err_html}"
            "</li>"
        )
    return (
        '<div style="font-family:-apple-system,Segoe UI,Helvetica,Arial,sans-serif;'
        'max-width:600px;color:#222">'
        f'<h2 style="margin:0 0 12px 0">Batch complete</h2>'
        f'<div style="color:#666;font-size:13px;margin-bottom:18px">'
        f"Batch <code>{_escape(batch_id)}</code> · {len(rows)} jobs</div>"
        f'<ul style="list-style:disc;padding-left:20px;margin:0">{"".join(items)}</ul>'
        f'<div style="color:#999;font-size:12px;margin-top:24px">— Resume Factory</div>'
        "</div>"
    )


def _escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _workspace_url(settings: Settings, job_id: str) -> str:
    return f"{settings.public_base_url.rstrip('/')}/jobs/{job_id}"


# ---------- transport ----------


def _send(msg: EmailMessage, settings: Settings) -> None:
    """Send via SMTP. Splits SSL (port 465) vs STARTTLS (587/25) by port number."""
    if settings.smtp_port == 465:
        smtp_class: type[smtplib.SMTP] = smtplib.SMTP_SSL
    else:
        smtp_class = smtplib.SMTP
    with smtp_class(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_use_tls and settings.smtp_port != 465:
            smtp.starttls()
        if settings.smtp_user and settings.smtp_password:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)
