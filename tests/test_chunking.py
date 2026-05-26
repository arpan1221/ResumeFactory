"""Verify markdown chunking produces sensible CorpusChunks."""

from __future__ import annotations

from pathlib import Path

from app.retrieval import chunking


def test_chunks_from_experience_file(tmp_path: Path) -> None:
    md = tmp_path / "parcyl.md"
    md.write_text(
        """---
role: Founding Engineer
company: Parcyl
archetype_tags: [founding_engineer]
stack: [langchain, duckdb]
---

## Architecture

- Architected the agentic platform handling 200M rows.
  - tags: [agentic, langchain]
  - metric: "200M rows"
  - archetypes: [founding_engineer]

- Reduced latency from 45s to 0.25s.
  - tags: [performance]
  - signature: true

## Stack details (do not invent beyond this)

- Backend: NestJS
""",
        encoding="utf-8",
    )

    rows = chunking.chunks_from_experience_file(md)
    # Two bullets from Architecture section; Stack details section is filtered out.
    assert len(rows) == 2
    first, second = rows
    assert "200M rows" in first["text"]
    assert "founding_engineer" in first["archetype_tags"]
    assert first["role"] == "Founding Engineer"
    assert first["company"] == "Parcyl"
    assert "45s to 0.25s" in second["text"]


def test_chunks_from_archetype_file(tmp_path: Path) -> None:
    md = tmp_path / "founding-engineer.md"
    md.write_text(
        """---
archetype: founding_engineer
description: First eng hires.
---

## Lead with

- end-to-end ownership

## De-emphasize

- pure research
""",
        encoding="utf-8",
    )

    rows = chunking.chunks_from_archetype_file(md)
    assert len(rows) == 2
    titles = {r["text"].split("\n")[0] for r in rows}
    assert "## Lead with" in titles
    assert "## De-emphasize" in titles
    for r in rows:
        assert r["archetype_tags"] == ["founding_engineer"]
