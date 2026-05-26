"""Walk the corpus, chunk + embed everything, populate LanceDB.

Run with: `python scripts/reindex.py` or `make index`.

This is idempotent: existing rows with the same chunk_id are replaced.
Safe to run on every container start.
"""

from __future__ import annotations

import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings
from app.retrieval import chunking, embeddings, store

log = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s :: %(message)s")


def main() -> None:
    settings = get_settings()
    corpus = settings.corpus_dir
    if not corpus.exists():
        log.error("corpus dir not found: %s", corpus)
        sys.exit(1)

    store.ensure_tables()

    # ---- experience vault ----
    exp_dir = corpus / "experience-vault"
    exp_rows: list[dict] = []
    if exp_dir.exists():
        for md in sorted(exp_dir.glob("*.md")):
            if md.name.upper() == "CLAUDE.MD":
                continue
            rows = chunking.chunks_from_experience_file(md)
            exp_rows.extend(rows)
            log.info("experience: %s → %d chunks", md.name, len(rows))
    _embed_and_upsert(exp_rows, "experience_chunks")

    # ---- archetype playbooks ----
    arch_dir = corpus / "archetypes"
    arch_rows: list[dict] = []
    if arch_dir.exists():
        for md in sorted(arch_dir.glob("*.md")):
            if md.name.upper() == "CLAUDE.MD":
                continue
            rows = chunking.chunks_from_archetype_file(md)
            arch_rows.extend(rows)
            log.info("archetype: %s → %d chunks", md.name, len(rows))
    # Archetype rows go into experience_chunks too — they're contextual material
    # the generator can lean on the same way as experience bullets.
    _embed_and_upsert(arch_rows, "experience_chunks")

    # ---- past resumes ----
    pr_dir = corpus / "past-resumes"
    pr_rows: list[dict] = []
    if pr_dir.exists():
        for resume_dir in sorted(pr_dir.iterdir()):
            if not resume_dir.is_dir():
                continue
            resume_tex = resume_dir / "resume.tex"
            metadata = resume_dir / "metadata.yaml"
            if resume_tex.exists():
                pr_rows.extend(
                    chunking.chunks_from_past_resume(resume_tex, metadata)
                )
                log.info("past resume: %s", resume_dir.name)
    _embed_and_upsert(pr_rows, "past_resumes")

    # ---- past cover letters ----
    pcl_dir = corpus / "past-cover-letters"
    pcl_rows: list[dict] = []
    if pcl_dir.exists():
        for cl_dir in sorted(pcl_dir.iterdir()):
            if not cl_dir.is_dir():
                continue
            tex = cl_dir / "cover_letter.tex"
            metadata = cl_dir / "metadata.yaml"
            if tex.exists():
                pcl_rows.extend(chunking.chunks_from_cover_letter(tex, metadata))
                log.info("past cover letter: %s", cl_dir.name)
    _embed_and_upsert(pcl_rows, "cover_letters")

    # ---- past answers ----
    pa_dir = corpus / "past-answers"
    pa_rows: list[dict] = []
    if pa_dir.exists():
        for ans_dir in sorted(pa_dir.iterdir()):
            if not ans_dir.is_dir():
                continue
            answers = ans_dir / "answers.json"
            if answers.exists():
                pa_rows.extend(chunking.chunks_from_past_answers(answers))
                log.info("past answers: %s", ans_dir.name)
    _embed_and_upsert(pa_rows, "past_answers")

    log.info("reindex complete")


def _embed_and_upsert(rows: list[dict], table: str, batch_size: int = 32) -> None:
    if not rows:
        log.info("table %s: no rows", table)
        return
    log.info("table %s: embedding %d rows", table, len(rows))
    texts = [r["text"] for r in rows]
    vectors: list[list[float]] = []
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        vectors.extend(embeddings.embed_batch(batch, input_type="document"))
    for r, v in zip(rows, vectors, strict=True):
        r["vector"] = v
    store.upsert(table, rows)
    log.info("table %s: upserted %d rows", table, len(rows))


if __name__ == "__main__":
    main()
