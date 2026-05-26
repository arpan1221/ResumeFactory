"""Stage 10a: save artifacts to disk + return paths for the JobResult.

Writes everything for a job under {output_dir}/{job_id}/. Returns a dict
of paths (relative URLs that the API layer can serve as static files).

After saving, calls index_writer to add the new resume to LanceDB so it
can be a scaffold for future runs, and git_writer to commit the bundle to
the corpus repo if configured.
"""

from __future__ import annotations

import json
import logging
import shutil
import zipfile
from pathlib import Path
from typing import Any

from app.config import get_settings
from app.schemas import (
    ApplicationAnswer,
    ATSReport,
    ClassifierOutput,
    FactCheckReport,
    JobInput,
)
from app.storage import git_writer, index_writer

log = logging.getLogger(__name__)


def save_artifacts(
    job_id: str,
    resume_tex: str,
    resume_pdf_path: str | None,
    cover_letter_tex: str,
    cover_letter_pdf_path: str | None,
    answers: list[ApplicationAnswer],
    payload: JobInput,
    classifier_output: ClassifierOutput,
    ats_report: ATSReport,
    fact_check_report: FactCheckReport,
    refinement_passes: int,
) -> dict[str, str]:
    """Save all artifacts for a job. Returns a dict of artifact name → URL path."""
    settings = get_settings()
    job_dir = settings.output_dir / job_id
    job_dir.mkdir(parents=True, exist_ok=True)

    # Write tex/pdf for resume (tex is always present; pdf only if compile succeeded)
    (job_dir / "resume.tex").write_text(resume_tex, encoding="utf-8")
    (job_dir / "cover_letter.tex").write_text(cover_letter_tex, encoding="utf-8")

    # PDFs are already in job_dir from the compile step. No-op move is fine.
    if resume_pdf_path:
        _ensure_at(Path(resume_pdf_path), job_dir / "resume.pdf")
    if cover_letter_pdf_path:
        _ensure_at(Path(cover_letter_pdf_path), job_dir / "cover_letter.pdf")

    # Application answers
    answers_data: list[dict[str, Any]] = [a.model_dump() for a in answers]
    (job_dir / "answers.json").write_text(json.dumps(answers_data, indent=2), encoding="utf-8")

    # Job-level metadata
    metadata = {
        "job_id": job_id,
        "input": payload.model_dump(),
        "classifier": classifier_output.model_dump(),
        "ats_report": ats_report.model_dump(),
        "fact_check_report": fact_check_report.model_dump(),
        "refinement_passes": refinement_passes,
    }
    (job_dir / "metadata.json").write_text(json.dumps(metadata, indent=2, default=str), encoding="utf-8")

    # Bundle zip for one-shot download
    bundle_path = job_dir / "bundle.zip"
    _write_bundle(job_dir, bundle_path)

    # Index the new resume so it can scaffold future runs in this archetype.
    try:
        index_writer.index_new_resume(
            job_id=job_id,
            resume_tex=resume_tex,
            archetype=classifier_output.archetype.value,
            role=classifier_output.role_title,
            company=classifier_output.company,
            ats_score=ats_report.score,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("index write-back failed (non-fatal): %s", exc)

    # Commit to corpus repo if configured.
    try:
        git_writer.commit_job(job_id=job_id, job_dir=job_dir, payload=payload)
    except Exception as exc:  # noqa: BLE001
        log.warning("git write-back failed (non-fatal): %s", exc)

    base = f"/jobs/{job_id}"
    return {
        "resume_tex": f"{base}/resume.tex",
        "resume_pdf": f"{base}/resume.pdf" if (job_dir / "resume.pdf").exists() else None,
        "cover_letter_tex": f"{base}/cover_letter.tex",
        "cover_letter_pdf": f"{base}/cover_letter.pdf" if (job_dir / "cover_letter.pdf").exists() else None,
        "answers_json": f"{base}/answers.json",
        "bundle_zip": f"{base}/bundle.zip",
    }


def _ensure_at(src: Path, dst: Path) -> None:
    if src.resolve() == dst.resolve():
        return
    if src.exists():
        shutil.copyfile(src, dst)


def _write_bundle(job_dir: Path, bundle_path: Path) -> None:
    with zipfile.ZipFile(bundle_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in job_dir.iterdir():
            if p.name == bundle_path.name or p.is_dir():
                continue
            zf.write(p, arcname=p.name)
