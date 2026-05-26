"""Outbound notifications (Phase 17, ADR-008).

One module, one channel for now (email). Designed so that adding a second
channel later (e.g., browser push) doesn't reshape the API: the orchestrator
calls a single `notify_batch_complete(...)` entry point.
"""
