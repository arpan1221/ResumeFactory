"""Queue + batching backbone (Phase 12, ADR-008).

Jobs land in SQLite, the worker flushes them to the Anthropic Batches API
when N pending jobs accumulate or the oldest pending job is older than T.
The poller waits on Anthropic, then fans completed drafts through the rest
of the pipeline.
"""
