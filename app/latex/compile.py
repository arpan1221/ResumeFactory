"""pdflatex compile + page-count check.

Runs pdflatex twice (the second pass resolves cross-references and gets
the page count right), then uses pdfinfo to verify single-page output.

Returns a CompileResult with .success indicating whether a PDF was produced
at all. Page count is checked separately by the orchestrator so it can
trigger a trim refinement pass when overflow is the only issue.
"""

from __future__ import annotations

import logging
import re
import shutil
import subprocess
from pathlib import Path

from app.errors import CompileError
from app.schemas import CompileResult

log = logging.getLogger(__name__)


def compile_with_page_check(
    tex_source: str,
    out_dir: Path,
    name: str,
    max_pages: int = 1,
) -> CompileResult:
    """Compile a .tex string to PDF, return result + page count.

    Args:
        tex_source: the .tex content as a string
        out_dir: where to write resume.tex / resume.pdf / resume.log
        name: filename stem (e.g. "resume" or "cover_letter")
        max_pages: target page count; the result still returns even on overflow,
                   the orchestrator decides what to do with it
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    tex_path = out_dir / f"{name}.tex"
    pdf_path = out_dir / f"{name}.pdf"
    log_path = out_dir / f"{name}.log"
    tex_path.write_text(tex_source, encoding="utf-8")

    if not shutil.which("pdflatex"):
        raise CompileError(
            "pdflatex not found in PATH; install TeX Live (see docs/runbook.md)"
        )

    log_text = ""
    success = False
    for pass_num in (1, 2):
        try:
            proc = subprocess.run(
                [
                    "pdflatex",
                    "-interaction=nonstopmode",
                    "-halt-on-error",
                    tex_path.name,
                ],
                capture_output=True,
                text=True,
                timeout=60,
                cwd=str(out_dir),
            )
            log_text = proc.stdout + "\n" + proc.stderr
            if proc.returncode == 0 and pdf_path.exists():
                success = True
            else:
                log.warning("pdflatex pass %d nonzero exit (rc=%d)", pass_num, proc.returncode)
        except subprocess.TimeoutExpired:
            raise CompileError(f"pdflatex timed out on pass {pass_num}") from None
        except Exception as exc:  # noqa: BLE001
            raise CompileError(f"pdflatex pass {pass_num} failed: {exc}") from exc

    # Write the log even on failure so the user can inspect it.
    log_path.write_text(log_text, encoding="utf-8")

    page_count = _count_pages(pdf_path) if pdf_path.exists() else 0
    return CompileResult(
        pdf_path=str(pdf_path),
        page_count=page_count,
        log_excerpt=_excerpt_log(log_text),
        success=success and page_count > 0,
    )


def _count_pages(pdf_path: Path) -> int:
    """Use pdfinfo if available; fall back to pypdf."""
    if shutil.which("pdfinfo"):
        try:
            proc = subprocess.run(
                ["pdfinfo", str(pdf_path)],
                capture_output=True,
                text=True,
                timeout=10,
            )
            m = re.search(r"^Pages:\s+(\d+)", proc.stdout, re.MULTILINE)
            if m:
                return int(m.group(1))
        except Exception as exc:  # noqa: BLE001
            log.warning("pdfinfo failed, falling back to pypdf: %s", exc)
    try:
        from pypdf import PdfReader

        return len(PdfReader(str(pdf_path)).pages)
    except Exception as exc:  # noqa: BLE001
        log.error("page count failed: %s", exc)
        return 0


def _excerpt_log(log_text: str) -> str:
    """Pull the most useful chunk of a pdflatex log for diagnostics."""
    if not log_text:
        return ""
    # Look for the first "! " line (LaTeX error marker), grab surrounding context.
    error_match = re.search(r"^! .+", log_text, re.MULTILINE)
    if error_match:
        start = max(0, error_match.start() - 200)
        end = min(len(log_text), error_match.end() + 800)
        return log_text[start:end]
    # No explicit error: return the last 1500 chars.
    return log_text[-1500:]
