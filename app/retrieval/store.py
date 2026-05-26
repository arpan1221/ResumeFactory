"""LanceDB persistence layer.

Three tables on disk under settings.lancedb_dir:
  - experience_chunks: bullets + metadata from corpus/experience-vault/
  - past_resumes:      full past resumes with archetype + role metadata
  - past_answers:      application question answers with question metadata

This module exposes search functions used by the retriever and write
functions used by scripts/reindex.py and storage/index_writer.py.
"""

from __future__ import annotations

import logging
from pathlib import Path

import lancedb
import pyarrow as pa

from app.config import get_settings
from app.schemas import CorpusChunk

log = logging.getLogger(__name__)


# Vector dimension for voyage-3.
EMBED_DIM = 1024


def _db() -> lancedb.DBConnection:
    settings = get_settings()
    Path(settings.lancedb_dir).mkdir(parents=True, exist_ok=True)
    return lancedb.connect(str(settings.lancedb_dir))


def _schema() -> pa.Schema:
    return pa.schema(
        [
            pa.field("chunk_id", pa.string()),
            pa.field("source_path", pa.string()),
            pa.field("text", pa.string()),
            pa.field("vector", pa.list_(pa.float32(), EMBED_DIM)),
            pa.field("archetype_tags", pa.list_(pa.string())),
            pa.field("tags", pa.list_(pa.string())),
            pa.field("role", pa.string()),
            pa.field("company", pa.string()),
            pa.field("metadata_json", pa.string()),
        ]
    )


def ensure_tables() -> None:
    db = _db()
    for name in ("experience_chunks", "past_resumes", "past_answers", "cover_letters"):
        if name not in db.table_names():
            db.create_table(name, schema=_schema())
            log.info("created LanceDB table %s", name)


def upsert(table_name: str, rows: list[dict]) -> None:
    if not rows:
        return
    db = _db()
    ensure_tables()
    tbl = db.open_table(table_name)
    # Delete existing rows with the same chunk_ids, then add.
    ids = [r["chunk_id"] for r in rows]
    if ids:
        in_list = ", ".join(f"'{i}'" for i in ids)
        try:
            tbl.delete(f"chunk_id IN ({in_list})")
        except Exception as exc:  # noqa: BLE001
            log.debug("delete-before-insert no-op: %s", exc)
    tbl.add(rows)


def search_experience(
    query_vec: list[float],
    archetype: str,
    keywords: list[str],
    top_k: int = 12,
) -> list[CorpusChunk]:
    db = _db()
    ensure_tables()
    tbl = db.open_table("experience_chunks")
    q = tbl.search(query_vec).limit(top_k * 2)
    # Soft filter on archetype tag; do not hard-exclude so we can still surface
    # universally relevant bullets (e.g. signature metrics).
    rows = q.to_list()
    rows = _rerank_for_archetype(rows, archetype, keywords)
    return [_row_to_chunk(r) for r in rows[:top_k]]


def search_past_resumes(
    query_vec: list[float], archetype: str, top_k: int = 1
) -> list[CorpusChunk]:
    db = _db()
    ensure_tables()
    tbl = db.open_table("past_resumes")
    # LanceDB uses DataFusion SQL; array membership is `array_has(col, value)`.
    # Some versions are inconsistent about array filter syntax across releases,
    # so we try the filtered query and fall back to unfiltered on any error.
    rows: list[dict] = []
    try:
        rows = (
            tbl.search(query_vec)
            .where(f"array_has(archetype_tags, '{archetype}')", prefilter=True)
            .limit(top_k)
            .to_list()
        )
    except Exception as exc:  # noqa: BLE001
        log.debug("past_resumes archetype filter failed (%s); falling back", exc)
    if not rows:
        rows = tbl.search(query_vec).limit(top_k).to_list()
    return [_row_to_chunk(r) for r in rows]


def search_cover_letters(
    query_vec: list[float], archetype: str, top_k: int = 2
) -> list[CorpusChunk]:
    db = _db()
    ensure_tables()
    tbl = db.open_table("cover_letters")
    rows = tbl.search(query_vec).limit(top_k).to_list()
    return [_row_to_chunk(r) for r in rows]


def search_past_answers(
    query_vec: list[float], question_shape: str, top_k: int = 3
) -> list[CorpusChunk]:
    db = _db()
    ensure_tables()
    tbl = db.open_table("past_answers")
    rows = tbl.search(query_vec).limit(top_k).to_list()
    return [_row_to_chunk(r) for r in rows]


def _rerank_for_archetype(rows: list[dict], archetype: str, keywords: list[str]) -> list[dict]:
    """Boost rows tagged with the target archetype and rows whose text mentions keywords."""
    kw_lower = [k.lower() for k in keywords]
    for r in rows:
        score = r.get("_distance", 0.0)
        # Lower distance is better; we'll subtract a small bonus for matches.
        if archetype in (r.get("archetype_tags") or []):
            score -= 0.1
        text_lower = (r.get("text") or "").lower()
        kw_hits = sum(1 for k in kw_lower if k in text_lower)
        score -= 0.02 * kw_hits
        r["_rerank_score"] = score
    rows.sort(key=lambda r: r.get("_rerank_score", 0.0))
    return rows


def _row_to_chunk(row: dict) -> CorpusChunk:
    import json as _json
    md_raw = row.get("metadata_json") or "{}"
    try:
        metadata = _json.loads(md_raw)
    except Exception:  # noqa: BLE001
        metadata = {}
    return CorpusChunk(
        chunk_id=row["chunk_id"],
        source_path=row["source_path"],
        text=row["text"],
        metadata=metadata,
        score=row.get("_rerank_score") or row.get("_distance"),
    )
