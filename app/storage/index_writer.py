"""Stage 10b: write the new resume back to LanceDB.

A resume that scored well becomes a scaffold for future runs in the same
archetype. This module embeds the new resume and adds it to the
`past_resumes` table.

We only index runs that passed the quality bar — degraded runs would
poison the scaffold pool.
"""

from __future__ import annotations

import json
import logging

from app.retrieval import embeddings, store

log = logging.getLogger(__name__)

# Minimum ATS score for a resume to be indexed as a future scaffold.
MIN_SCAFFOLD_SCORE = 80


def index_new_resume(
    job_id: str,
    resume_tex: str,
    archetype: str,
    role: str,
    company: str,
    ats_score: int,
) -> None:
    if ats_score < MIN_SCAFFOLD_SCORE:
        log.info(
            "skipping index of resume (score %d < %d)", ats_score, MIN_SCAFFOLD_SCORE
        )
        return

    chunk_id = f"past_resume:{job_id}"
    vector = embeddings.embed_one(resume_tex, input_type="document")

    row = {
        "chunk_id": chunk_id,
        "source_path": f"jobs/{job_id}/resume.tex",
        "text": resume_tex,
        "vector": vector,
        "archetype_tags": [archetype],
        "tags": [],
        "role": role,
        "company": company,
        "metadata_json": json.dumps({"ats_score": ats_score, "job_id": job_id}),
    }
    store.upsert("past_resumes", [row])
    log.info("indexed past_resume %s (archetype=%s score=%d)", chunk_id, archetype, ats_score)
