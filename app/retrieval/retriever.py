"""Retrieval orchestration.

Builds a `RetrievalBundle` from a JD + archetype + keywords by querying
LanceDB across three tables (experience_chunks, past_resumes, past_answers)
and reading static files (template, archetype playbook).

The retriever is the only place that reads from corpus/ at request time;
agents are pure functions of the bundle.
"""

from __future__ import annotations

import logging
from pathlib import Path

from app.config import get_settings
from app.errors import RetrievalError
from app.retrieval import embeddings, store
from app.schemas import ClassifierOutput, RetrievalBundle

log = logging.getLogger(__name__)


def retrieve(classifier_output: ClassifierOutput, job_description: str) -> RetrievalBundle:
    """Assemble the bundle of context the generator needs."""
    settings = get_settings()

    # 1. Embed the JD (use a digest of JD + keywords for the query).
    query_text = (
        job_description + "\n\nKeywords: " + ", ".join(classifier_output.keywords)
    )
    query_vec = embeddings.embed_one(query_text)

    # 2. Pull the best scaffold past resume for this archetype.
    scaffold_resume = None
    scaffold_path = None
    try:
        scaffold_hits = store.search_past_resumes(
            query_vec,
            archetype=classifier_output.archetype.value,
            top_k=settings.retrieval_top_k_scaffold,
        )
        if scaffold_hits:
            scaffold_resume = scaffold_hits[0].text
            scaffold_path = scaffold_hits[0].source_path
    except Exception as exc:  # noqa: BLE001
        log.warning("scaffold lookup failed (non-fatal): %s", exc)

    # 3. Pull top experience chunks (hybrid: archetype-tagged first, then vector).
    experience_chunks = store.search_experience(
        query_vec,
        archetype=classifier_output.archetype.value,
        keywords=classifier_output.keywords,
        top_k=settings.retrieval_top_k_experience,
    )
    if not experience_chunks:
        raise RetrievalError(
            "no experience chunks returned; is the LanceDB index populated? "
            "run `make index` and check corpus/experience-vault/."
        )

    # 4. Cover-letter voice samples (also archetype-aware).
    cover_voice = store.search_cover_letters(
        query_vec,
        archetype=classifier_output.archetype.value,
        top_k=settings.retrieval_top_k_cover_voice,
    )

    # 5. Static reads: template and archetype playbook.
    template = _read_file(settings.corpus_dir / "templates" / "resume.tex.j2")
    playbook = _read_file(
        settings.corpus_dir / "archetypes" / f"{classifier_output.archetype.value.replace('_', '-')}.md"
    )

    return RetrievalBundle(
        scaffold_resume=scaffold_resume,
        scaffold_resume_path=scaffold_path,
        experience_chunks=experience_chunks,
        archetype_playbook=playbook,
        past_answer_chunks=[],  # populated only when application questions are present
        cover_letter_voice_samples=[c.text for c in cover_voice],
        template=template,
    )


def _read_file(path: Path) -> str:
    if not path.exists():
        log.warning("expected file missing: %s", path)
        return ""
    return path.read_text(encoding="utf-8")
