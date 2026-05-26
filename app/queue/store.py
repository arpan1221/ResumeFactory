"""Async SQLite wrapper for the queue.

Single source of truth for queue + batch state. All writes go through this
module so the worker and poller never reach into the DB directly.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse, urlunparse

import aiosqlite
from pydantic import BaseModel, Field

from app.config import get_settings

log = logging.getLogger(__name__)

QueueStatus = Literal["pending", "batched", "running", "complete", "failed", "stuck"]
BatchStatus = Literal["submitting", "in_progress", "ended", "failed"]

_SCHEMA_PATH = Path(__file__).parent / "schema.sql"


# ---------- typed rows ----------


class QueueJob(BaseModel):
    id: str
    status: QueueStatus
    priority: int = 0
    url: str | None = None
    canonical_url: str | None = None
    role_title: str | None = None
    company: str | None = None
    location: str | None = None
    page_html: str | None = None
    jd_text: str | None = None
    notes: str | None = None
    classifier_json: str | None = None
    bundle_json: str | None = None
    batch_id: str | None = None
    custom_id: str | None = None
    attempt: int = 0
    result_json: str | None = None
    cost_usd: float = 0.0
    error: str | None = None
    created_at: str
    updated_at: str


class Batch(BaseModel):
    id: str
    anthropic_batch_id: str | None = None
    status: BatchStatus
    job_count: int
    submitted_at: str
    completed_at: str | None = None
    cost_usd: float = 0.0
    error: str | None = None


# ---------- helpers ----------


def _now() -> str:
    return datetime.now(UTC).isoformat()


def canonicalize_url(raw_url: str) -> str:
    """Strip query + fragment for dedup. LinkedIn's `/jobs/view/12345/?refId=...`
    must collapse to a single canonical form."""
    try:
        parsed = urlparse(raw_url)
    except ValueError:
        return raw_url
    return urlunparse((parsed.scheme, parsed.netloc, parsed.path, "", "", ""))


# ---------- store ----------


class QueueStore:
    """Thin async wrapper around aiosqlite. One instance per process."""

    def __init__(self, db_path: Path | None = None) -> None:
        self._db_path = db_path or get_settings().queue_db_path

    async def initialize(self) -> None:
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        async with aiosqlite.connect(self._db_path) as db:
            await db.executescript(_SCHEMA_PATH.read_text())
            await db.commit()

    @asynccontextmanager
    async def _connect(self) -> AsyncIterator[aiosqlite.Connection]:
        """Open a connection, set row_factory, yield it.

        aiosqlite's Connection is awaitable AND a context manager — but you
        can use only ONE of those at a time. We yield through an async
        context manager so callers stay `async with self._connect() as db:`.
        """
        async with aiosqlite.connect(self._db_path) as db:
            db.row_factory = aiosqlite.Row
            yield db

    # ---- queue_jobs ----

    async def find_active_by_canonical(self, canonical_url: str) -> QueueJob | None:
        """Return an existing non-terminal job for this URL, if any (dedup)."""
        async with self._connect() as db:
            cur = await db.execute(
                "SELECT * FROM queue_jobs "
                "WHERE canonical_url = ? AND status IN ('pending','batched','running','complete') "
                "ORDER BY created_at DESC LIMIT 1",
                (canonical_url,),
            )
            row = await cur.fetchone()
            return QueueJob(**dict(row)) if row else None

    async def insert_job(self, *, payload: dict[str, Any]) -> QueueJob:
        job_id = payload.get("id") or str(uuid.uuid4())
        now = _now()
        row = {
            "id": job_id,
            "status": "pending",
            "priority": payload.get("priority", 0),
            "url": payload.get("url"),
            "canonical_url": payload.get("canonical_url"),
            "role_title": payload.get("role_title"),
            "company": payload.get("company"),
            "location": payload.get("location"),
            "page_html": payload.get("page_html"),
            "jd_text": payload.get("jd_text"),
            "notes": payload.get("notes"),
            "attempt": 0,
            "cost_usd": 0.0,
            "created_at": now,
            "updated_at": now,
        }
        async with self._connect() as db:
            await db.execute(
                """INSERT INTO queue_jobs
                   (id, status, priority, url, canonical_url, role_title, company, location,
                    page_html, jd_text, notes, attempt, cost_usd, created_at, updated_at)
                   VALUES (:id, :status, :priority, :url, :canonical_url, :role_title, :company,
                           :location, :page_html, :jd_text, :notes, :attempt, :cost_usd,
                           :created_at, :updated_at)""",
                row,
            )
            await db.commit()
        return QueueJob(**row)

    async def get_job(self, job_id: str) -> QueueJob | None:
        async with self._connect() as db:
            cur = await db.execute("SELECT * FROM queue_jobs WHERE id = ?", (job_id,))
            row = await cur.fetchone()
            return QueueJob(**dict(row)) if row else None

    async def list_jobs(
        self,
        *,
        status: QueueStatus | None = None,
        limit: int = 50,
    ) -> list[QueueJob]:
        async with self._connect() as db:
            if status:
                cur = await db.execute(
                    "SELECT * FROM queue_jobs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, limit),
                )
            else:
                cur = await db.execute(
                    "SELECT * FROM queue_jobs ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                )
            rows = await cur.fetchall()
            return [QueueJob(**dict(r)) for r in rows]

    async def list_pending(self) -> list[QueueJob]:
        async with self._connect() as db:
            cur = await db.execute(
                "SELECT * FROM queue_jobs WHERE status = 'pending' ORDER BY created_at ASC",
            )
            rows = await cur.fetchall()
            return [QueueJob(**dict(r)) for r in rows]

    async def jobs_for_batch(self, batch_id: str) -> list[QueueJob]:
        async with self._connect() as db:
            cur = await db.execute(
                "SELECT * FROM queue_jobs WHERE batch_id = ? ORDER BY created_at ASC",
                (batch_id,),
            )
            rows = await cur.fetchall()
            return [QueueJob(**dict(r)) for r in rows]

    async def update_job(self, job_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = _now()
        assignments = ", ".join(f"{k} = :{k}" for k in fields)
        async with self._connect() as db:
            await db.execute(
                f"UPDATE queue_jobs SET {assignments} WHERE id = :id",  # noqa: S608
                {**fields, "id": job_id},
            )
            await db.commit()

    # ---- batches ----

    async def insert_batch(self, *, job_count: int) -> Batch:
        batch_id = str(uuid.uuid4())
        now = _now()
        row = {
            "id": batch_id,
            "anthropic_batch_id": None,
            "status": "submitting",
            "job_count": job_count,
            "submitted_at": now,
            "completed_at": None,
            "cost_usd": 0.0,
            "error": None,
        }
        async with self._connect() as db:
            await db.execute(
                """INSERT INTO batches
                   (id, anthropic_batch_id, status, job_count, submitted_at, completed_at, cost_usd, error)
                   VALUES (:id, :anthropic_batch_id, :status, :job_count, :submitted_at,
                           :completed_at, :cost_usd, :error)""",
                row,
            )
            await db.commit()
        return Batch(**row)

    async def update_batch(self, batch_id: str, **fields: Any) -> None:
        if not fields:
            return
        assignments = ", ".join(f"{k} = :{k}" for k in fields)
        async with self._connect() as db:
            await db.execute(
                f"UPDATE batches SET {assignments} WHERE id = :id",  # noqa: S608
                {**fields, "id": batch_id},
            )
            await db.commit()

    async def get_batch(self, batch_id: str) -> Batch | None:
        async with self._connect() as db:
            cur = await db.execute("SELECT * FROM batches WHERE id = ?", (batch_id,))
            row = await cur.fetchone()
            return Batch(**dict(row)) if row else None

    async def list_open_batches(self) -> list[Batch]:
        async with self._connect() as db:
            cur = await db.execute(
                "SELECT * FROM batches WHERE status IN ('submitting','in_progress')",
            )
            rows = await cur.fetchall()
            return [Batch(**dict(r)) for r in rows]


# ---------- module singleton ----------

_store: QueueStore | None = None


def get_store() -> QueueStore:
    global _store
    if _store is None:
        _store = QueueStore()
    return _store


# allow tests to inject a clean store
def set_store_for_testing(store: QueueStore | None) -> None:
    global _store
    _store = store


# Stats used by the worker to decide when to flush.
class FlushStats(BaseModel):
    pending_count: int
    oldest_pending_age_s: float = Field(default=0.0)


async def flush_stats(store: QueueStore) -> FlushStats:
    async with store._connect() as db:
        cur = await db.execute(
            "SELECT COUNT(*), MIN(created_at) FROM queue_jobs "
            "WHERE status = 'pending' AND priority = 0",
        )
        row = await cur.fetchone()
        count = row[0] or 0
        oldest = row[1]
    age = 0.0
    if oldest:
        delta = datetime.now(UTC) - datetime.fromisoformat(oldest)
        age = delta.total_seconds()
    return FlushStats(pending_count=count, oldest_pending_age_s=age)
