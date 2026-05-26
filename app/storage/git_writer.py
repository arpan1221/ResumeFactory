"""Stage 10c: commit job artifacts to the corpus git repo.

Optional. Disabled if CORPUS_REPO_URL is empty. When enabled, every
successful job adds a directory under corpus/past-resumes/ (and similar
for cover letters and answers) and pushes to the configured branch.

This is what makes the corpus compound over time: each run improves the
scaffold pool for future similar runs.
"""

from __future__ import annotations

import logging
import shutil
from datetime import datetime
from pathlib import Path

from app.config import get_settings
from app.schemas import JobInput

log = logging.getLogger(__name__)


def commit_job(job_id: str, job_dir: Path, payload: JobInput) -> None:
    """Commit the artifacts of a finished job back to the corpus repo.

    If git is not configured (no CORPUS_REPO_URL), this is a no-op.
    If git operations fail, log and swallow — write-back is best-effort.
    """
    settings = get_settings()
    if not settings.corpus_repo_url:
        log.debug("git write-back disabled (CORPUS_REPO_URL empty)")
        return

    try:
        from git import Repo  # noqa: F401  # availability check
    except ImportError:
        log.warning("GitPython not installed; skipping git write-back")
        return

    repo_path = Path(settings.lancedb_dir).parent / "corpus-repo"
    repo = _open_or_clone(repo_path, settings.corpus_repo_url, settings.corpus_repo_token)
    if repo is None:
        return

    today = datetime.utcnow().strftime("%Y-%m-%d")
    company_slug = _slug(payload.company or "unknown")
    role_slug = _slug(payload.role_title or "role")
    dest_dir = repo_path / "past-resumes" / f"{today}-{company_slug}-{role_slug}-{job_id[:8]}"
    dest_dir.mkdir(parents=True, exist_ok=True)

    # Copy relevant artifacts only (no bundle.zip — git LFS for that if needed).
    for fname in ("resume.tex", "resume.pdf", "cover_letter.tex", "cover_letter.pdf",
                  "answers.json", "metadata.json"):
        src = job_dir / fname
        if src.exists():
            shutil.copyfile(src, dest_dir / fname)
    # Save the JD alongside for traceability.
    (dest_dir / "job_description.md").write_text(payload.job_description, encoding="utf-8")

    try:
        repo.index.add([str(dest_dir.relative_to(repo_path))])
        repo.index.commit(f"resume-factory: {today} {company_slug} {role_slug} ({job_id[:8]})")
        origin = repo.remote("origin")
        origin.push(refspec=f"HEAD:{settings.corpus_repo_branch}")
        log.info("git write-back committed job %s", job_id)
    except Exception as exc:  # noqa: BLE001
        log.warning("git commit/push failed (non-fatal): %s", exc)


def _open_or_clone(repo_path: Path, url: str, token: str):  # noqa: ANN202
    from git import Repo

    auth_url = url
    if token and "://" in url:
        # Inject token into HTTPS URL.
        scheme, rest = url.split("://", 1)
        auth_url = f"{scheme}://x-access-token:{token}@{rest}"

    if repo_path.exists() and (repo_path / ".git").exists():
        try:
            repo = Repo(str(repo_path))
            repo.remote("origin").fetch()
            return repo
        except Exception as exc:  # noqa: BLE001
            log.warning("opening existing corpus repo failed: %s", exc)
            return None
    try:
        return Repo.clone_from(auth_url, str(repo_path))
    except Exception as exc:  # noqa: BLE001
        log.warning("cloning corpus repo failed: %s", exc)
        return None


def _slug(s: str) -> str:
    return "".join(c if c.isalnum() else "-" for c in s.lower()).strip("-") or "x"
