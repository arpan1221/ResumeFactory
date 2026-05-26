-- Queue + batching schema (ADR-008).
-- Single-writer SQLite is fine at this volume.

CREATE TABLE IF NOT EXISTS queue_jobs (
    id              TEXT PRIMARY KEY,
    status          TEXT NOT NULL,            -- pending | batched | running | complete | failed | stuck
    priority        INTEGER NOT NULL DEFAULT 0,
    url             TEXT,
    canonical_url   TEXT,                     -- url with tracking params stripped (for dedup)
    role_title      TEXT,
    company         TEXT,
    location        TEXT,
    page_html       TEXT,                     -- raw HTML as submitted; server-authoritative source
    jd_text         TEXT,                     -- parsed JD text
    notes           TEXT,
    -- snapshots of pre-batch pipeline state, so the poller can resume
    classifier_json TEXT,                     -- ClassifierOutput as JSON
    bundle_json     TEXT,                     -- RetrievalBundle as JSON
    -- batch linkage
    batch_id        TEXT,                     -- FK -> batches.id (nullable)
    custom_id       TEXT,                     -- per-job id inside the batch
    attempt         INTEGER NOT NULL DEFAULT 0,
    -- result + audit
    result_json     TEXT,                     -- JobResult as JSON when complete
    cost_usd        REAL NOT NULL DEFAULT 0.0,
    error           TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_queue_jobs_status   ON queue_jobs (status);
CREATE INDEX IF NOT EXISTS idx_queue_jobs_batch    ON queue_jobs (batch_id);
CREATE INDEX IF NOT EXISTS idx_queue_jobs_canonical ON queue_jobs (canonical_url);

CREATE TABLE IF NOT EXISTS batches (
    id                   TEXT PRIMARY KEY,    -- internal uuid
    anthropic_batch_id   TEXT,                -- msgbatch_xxx; nullable while still being built
    status               TEXT NOT NULL,       -- submitting | in_progress | ended | failed
    job_count            INTEGER NOT NULL,
    submitted_at         TEXT NOT NULL,
    completed_at         TEXT,
    cost_usd             REAL NOT NULL DEFAULT 0.0,
    error                TEXT
);
