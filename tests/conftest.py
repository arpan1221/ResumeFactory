"""Shared pytest fixtures."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest


@pytest.fixture(autouse=True)
def _isolate_settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Each test gets its own corpus/output/lancedb dirs.

    Tests that hit real APIs should still need ANTHROPIC_API_KEY / VOYAGE_API_KEY
    via the real env. Tests that mock the LLM don't need these.
    """
    monkeypatch.setenv("CORPUS_DIR", str(tmp_path / "corpus"))
    monkeypatch.setenv("OUTPUT_DIR", str(tmp_path / "outputs"))
    monkeypatch.setenv("LANCEDB_DIR", str(tmp_path / "lancedb"))
    # Provide dummy keys so Settings doesn't fail to construct in unit tests.
    monkeypatch.setenv("ANTHROPIC_API_KEY", os.environ.get("ANTHROPIC_API_KEY", "test-key"))
    monkeypatch.setenv("VOYAGE_API_KEY", os.environ.get("VOYAGE_API_KEY", "test-key"))
    monkeypatch.setenv("RESUME_FACTORY_KEY", "test-rf-key")

    # Clear the lru_cache on get_settings so each test sees fresh values.
    from app.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.fixture
def sample_jd() -> str:
    return (
        "We are looking for a Founding AI Engineer to join our seed-stage team. "
        "You will own end-to-end development of LLM-powered features in production, "
        "working with LangChain, FastAPI, and Postgres. The ideal candidate has shipped "
        "agentic systems at startups, can navigate ambiguity, and is comfortable with "
        "both backend infrastructure and frontend integration. Must have experience "
        "reducing latency in production LLM systems and managing vector retrieval at scale. "
        "Bonus: experience with DuckDB, Snowflake, or similar OLAP systems."
    )
