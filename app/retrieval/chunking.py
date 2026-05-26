"""Markdown chunking strategies.

Per-file-type rules:
  - experience-vault/*.md  → one chunk per bullet (preserves bullet-level grain)
  - archetypes/*.md        → one chunk per H2 section
  - past-resumes/**/resume.tex → one chunk per file (full document)
  - past-cover-letters/**/*.tex → one chunk per file
  - past-answers/**/*.json → one chunk per Q+A pair

The frontmatter (YAML) of experience-vault files supplies the role, company,
and archetype tags that go onto every bullet from that file.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import yaml


def chunks_from_experience_file(path: Path) -> list[dict]:
    """Chunk an experience-vault markdown file by bullet.

    Returns list of dicts ready to upsert into LanceDB (minus the vector,
    which the reindex script adds in batch).
    """
    raw = path.read_text(encoding="utf-8")
    fm, body = _split_frontmatter(raw)

    role = fm.get("role", "")
    company = fm.get("company", "")
    file_archetype_tags = fm.get("archetype_tags", []) or []
    stack = fm.get("stack", []) or []

    out: list[dict] = []
    # Walk H2 sections; within each section, top-level bullets are the chunks.
    sections = _split_sections(body)
    for section_title, section_body in sections:
        if section_title.lower() in ("do-not-claim", "stack details (do not invent beyond this)"):
            # These are not bullets to surface as content; they're contracts.
            continue
        bullets = _extract_top_level_bullets(section_body)
        for idx, bullet in enumerate(bullets):
            text = bullet["text"].strip()
            if not text:
                continue
            metadata = {
                "section": section_title,
                "role": role,
                "company": company,
                "stack": stack,
                **bullet.get("metadata", {}),
            }
            archetype_tags = list(
                set(file_archetype_tags + bullet.get("metadata", {}).get("archetypes", []))
            )
            tags = bullet.get("metadata", {}).get("tags", []) or []

            chunk_id = _chunk_id(f"{path.as_posix()}::{section_title}::{idx}")
            out.append(
                {
                    "chunk_id": chunk_id,
                    "source_path": str(path),
                    "text": text,
                    "archetype_tags": archetype_tags,
                    "tags": tags,
                    "role": role,
                    "company": company,
                    "metadata_json": json.dumps(metadata),
                }
            )
    return out


def chunks_from_archetype_file(path: Path) -> list[dict]:
    """One chunk per H2 section in an archetype playbook."""
    raw = path.read_text(encoding="utf-8")
    fm, body = _split_frontmatter(raw)
    archetype = fm.get("archetype", path.stem.replace("-", "_"))

    out: list[dict] = []
    for idx, (title, section_body) in enumerate(_split_sections(body)):
        text = f"## {title}\n\n{section_body.strip()}"
        chunk_id = _chunk_id(f"{path.as_posix()}::{idx}")
        out.append(
            {
                "chunk_id": chunk_id,
                "source_path": str(path),
                "text": text,
                "archetype_tags": [archetype],
                "tags": ["playbook", title.lower().replace(" ", "-")],
                "role": "",
                "company": "",
                "metadata_json": json.dumps({"section": title, "archetype": archetype}),
            }
        )
    return out


def chunks_from_past_resume(resume_path: Path, metadata_path: Path | None) -> list[dict]:
    """One chunk per past resume (full document)."""
    text = resume_path.read_text(encoding="utf-8")
    metadata: dict[str, Any] = {}
    archetype_tags: list[str] = []
    role = ""
    company = ""
    if metadata_path and metadata_path.exists():
        try:
            metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8")) or {}
            archetype_tags = [metadata.get("archetype")] if metadata.get("archetype") else []
            role = metadata.get("role_title", "") or ""
            company = metadata.get("company", "") or ""
        except Exception:
            pass

    chunk_id = _chunk_id(resume_path.as_posix())
    return [
        {
            "chunk_id": chunk_id,
            "source_path": str(resume_path),
            "text": text,
            "archetype_tags": archetype_tags,
            "tags": ["past-resume"],
            "role": role,
            "company": company,
            "metadata_json": json.dumps(metadata, default=str),
        }
    ]


def chunks_from_cover_letter(path: Path, metadata_path: Path | None) -> list[dict]:
    text = path.read_text(encoding="utf-8")
    metadata: dict[str, Any] = {}
    archetype_tags: list[str] = []
    if metadata_path and metadata_path.exists():
        try:
            metadata = yaml.safe_load(metadata_path.read_text(encoding="utf-8")) or {}
            archetype_tags = [metadata.get("archetype")] if metadata.get("archetype") else []
        except Exception:
            pass
    return [
        {
            "chunk_id": _chunk_id(path.as_posix()),
            "source_path": str(path),
            "text": text,
            "archetype_tags": archetype_tags,
            "tags": ["cover-letter"],
            "role": metadata.get("role_title", "") or "",
            "company": metadata.get("company", "") or "",
            "metadata_json": json.dumps(metadata, default=str),
        }
    ]


def chunks_from_past_answers(answers_path: Path) -> list[dict]:
    """One chunk per question+answer pair in an answers.json file."""
    try:
        data = json.loads(answers_path.read_text(encoding="utf-8"))
    except Exception:
        return []
    out: list[dict] = []
    for idx, entry in enumerate(data):
        q = entry.get("question", "")
        a = entry.get("answer", "")
        shape = entry.get("shape", "other")
        if not q or not a:
            continue
        text = f"Q: {q}\n\nA: {a}"
        out.append(
            {
                "chunk_id": _chunk_id(f"{answers_path.as_posix()}::{idx}"),
                "source_path": str(answers_path),
                "text": text,
                "archetype_tags": [],
                "tags": ["past-answer", shape],
                "role": "",
                "company": "",
                "metadata_json": json.dumps({"shape": shape, "question": q}),
            }
        )
    return out


# ---------- helpers ----------


_FRONTMATTER_RE = re.compile(r"^---\n(.*?)\n---\n(.*)$", re.DOTALL)


def _split_frontmatter(raw: str) -> tuple[dict, str]:
    m = _FRONTMATTER_RE.match(raw)
    if not m:
        return {}, raw
    try:
        fm = yaml.safe_load(m.group(1)) or {}
    except Exception:
        fm = {}
    return fm, m.group(2)


def _split_sections(body: str) -> list[tuple[str, str]]:
    """Split markdown by H2 headers into (title, body) tuples."""
    parts = re.split(r"^##\s+(.+?)\n", body, flags=re.MULTILINE)
    # parts is [pre, title1, body1, title2, body2, ...]
    sections: list[tuple[str, str]] = []
    if len(parts) <= 1:
        return [("body", body)]
    for i in range(1, len(parts), 2):
        if i + 1 < len(parts):
            sections.append((parts[i].strip(), parts[i + 1]))
    return sections


def _extract_top_level_bullets(section_body: str) -> list[dict]:
    """Pull top-level `- ...` bullets and their nested key:value metadata lines.

    A bullet:
        - Architected ScoutGPT...
          - tags: [agentic, langchain, ...]
          - metric: 200M+ rows
          - archetypes: [founding_engineer]
          - signature: true

    Returns: [{"text": "Architected ScoutGPT...",
               "metadata": {"tags": [...], "metric": "...", "archetypes": [...], "signature": True}}]
    """
    lines = section_body.splitlines()
    bullets: list[dict] = []
    current: dict | None = None
    for line in lines:
        if line.startswith("- "):
            if current:
                bullets.append(current)
            current = {"text": line[2:].rstrip(), "metadata": {}}
        elif current is not None and line.startswith("  - "):
            kv = line[4:]
            if ":" in kv:
                key, _, val = kv.partition(":")
                current["metadata"][key.strip()] = _parse_value(val.strip())
        elif current is not None and line.strip() and not line.startswith(" "):
            # End of bullet block.
            bullets.append(current)
            current = None
    if current:
        bullets.append(current)
    return bullets


def _parse_value(raw: str) -> Any:
    """Parse a bullet-metadata value: list, bool, or string."""
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        try:
            return [s.strip() for s in raw[1:-1].split(",") if s.strip()]
        except Exception:
            return raw
    if raw.lower() in ("true", "false"):
        return raw.lower() == "true"
    return raw


def _chunk_id(key: str) -> str:
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:16]
    return f"chunk_{h}"
