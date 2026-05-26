"""Normalize corpus/past-resumes/ into the per-resume subdirectory layout.

Input state (what you dumped in):
  past-resumes/
    RESUME_FOO.pdf
    RESUME_FOO.zip          (contains main.tex)
    RESUME_BAR.pdf          (no zip)
    RESUME_BAZ.zip          (no pdf)

Output state (what the indexer expects):
  past-resumes/
    RESUME_FOO/
      resume.tex            (from zip)
      resume.pdf            (copied)
    RESUME_BAR/
      resume.tex            (text extracted from pdf via pypdf)
      resume.pdf
    RESUME_BAZ/
      resume.tex
    _backup/                (all originals moved here, untouched)

Run dry-run first:
  python scripts/normalize_past_resumes.py

Apply for real:
  python scripts/normalize_past_resumes.py --apply
"""

from __future__ import annotations

import argparse
import logging
import re
import shutil
import sys
import zipfile
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(levelname)s :: %(message)s")
log = logging.getLogger(__name__)


def slugify(name: str) -> str:
    s = re.sub(r"[^A-Za-z0-9_-]+", "_", name).strip("_")
    return s or "untitled"


def base_key(filename: str) -> str:
    """Strip extension and trailing `(1)` / ` 2` / `_2` / trailing punctuation."""
    stem = Path(filename).stem
    # Collapse duplicate markers iteratively in case they stack.
    for _ in range(3):
        stem = re.sub(r"\s*\(\d+\)\s*$", "", stem)
        stem = re.sub(r"[\s_]+\d+\s*$", "", stem)
        stem = stem.rstrip(" _-")
    return stem.strip()


def extract_tex_from_zip(zip_path: Path) -> str | None:
    """Return the text of the most-likely main .tex file inside a zip."""
    try:
        with zipfile.ZipFile(zip_path) as zf:
            tex_names = [n for n in zf.namelist() if n.lower().endswith(".tex")]
            if not tex_names:
                return None
            # Prefer main.tex; otherwise shortest path (likely top-level).
            preferred = next((n for n in tex_names if Path(n).name.lower() == "main.tex"), None)
            chosen = preferred or sorted(tex_names, key=lambda n: (n.count("/"), len(n)))[0]
            with zf.open(chosen) as fh:
                return fh.read().decode("utf-8", errors="replace")
    except zipfile.BadZipFile:
        log.warning("bad zip, skipping: %s", zip_path.name)
        return None


def extract_text_from_pdf(pdf_path: Path) -> str | None:
    try:
        from pypdf import PdfReader
    except ImportError:
        log.error("pypdf not installed; cannot extract text from orphan PDFs")
        return None
    try:
        reader = PdfReader(str(pdf_path))
        parts = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(parts).strip()
        return text or None
    except Exception as exc:  # pypdf can raise many shapes of error
        log.warning("pdf extract failed for %s: %s", pdf_path.name, exc)
        return None


def plan(past_dir: Path) -> tuple[dict[str, dict], list[Path]]:
    """Group flat files by base key. Returns (groups, leftovers)."""
    groups: dict[str, dict] = {}
    leftovers: list[Path] = []
    for f in past_dir.iterdir():
        if f.is_dir() or f.name.startswith(".") or f.name.startswith("_"):
            continue
        ext = f.suffix.lower()
        if ext not in {".pdf", ".zip", ".tex"}:
            leftovers.append(f)
            continue
        key = base_key(f.name)
        slot = groups.setdefault(key, {})
        # If two files map to the same slot (e.g. duplicates), keep the first;
        # the rest get backed up but not promoted.
        slot.setdefault(ext, []).append(f)
    return groups, leftovers


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="commit changes (default: dry run)")
    ap.add_argument(
        "--past-dir",
        default="corpus/past-resumes",
        help="path to past-resumes directory",
    )
    args = ap.parse_args()

    past_dir = Path(args.past_dir).resolve()
    if not past_dir.exists():
        log.error("not found: %s", past_dir)
        return 1

    backup_dir = past_dir / "_backup"
    groups, leftovers = plan(past_dir)

    stats = {"paired": 0, "zip_only": 0, "pdf_only": 0, "skipped_dup": 0, "no_text": 0}
    actions: list[tuple[str, str]] = []  # (description, slug)
    used_slugs: set[str] = set()

    def unique_slug(base: str) -> str:
        candidate = base
        n = 2
        while candidate in used_slugs:
            candidate = f"{base}_v{n}"
            n += 1
        used_slugs.add(candidate)
        return candidate

    for key, slot in sorted(groups.items()):
        slug = unique_slug(slugify(key))
        target = past_dir / slug
        zips = slot.get(".zip", [])
        pdfs = slot.get(".pdf", [])
        texs = slot.get(".tex", [])

        tex_source = zips[0] if zips else (texs[0] if texs else None)
        pdf_source = pdfs[0] if pdfs else None

        # Categorize.
        if tex_source and pdf_source:
            kind = "paired"
        elif tex_source:
            kind = "zip_only"
        elif pdf_source:
            kind = "pdf_only"
        else:
            continue
        stats[kind] += 1

        # Track duplicates (extras beyond the first of each ext).
        extras = (
            zips[1:] + pdfs[1:] + texs[1:] if len(zips) + len(pdfs) + len(texs) > 1 else []
        )
        if extras:
            stats["skipped_dup"] += len(extras)

        actions.append((f"{kind:9s} → {slug}/", slug))

        if not args.apply:
            continue

        target.mkdir(parents=True, exist_ok=True)

        # Write resume.tex
        tex_text: str | None = None
        if tex_source and tex_source.suffix.lower() == ".zip":
            tex_text = extract_tex_from_zip(tex_source)
        elif tex_source and tex_source.suffix.lower() == ".tex":
            tex_text = tex_source.read_text(encoding="utf-8", errors="replace")
        elif pdf_source:
            tex_text = extract_text_from_pdf(pdf_source)

        if tex_text:
            (target / "resume.tex").write_text(tex_text, encoding="utf-8")
        else:
            stats["no_text"] += 1
            log.warning("no text extracted for %s", slug)

        # Copy PDF
        if pdf_source:
            shutil.copy2(pdf_source, target / "resume.pdf")

        # Back up originals (move so they're gone from the flat listing)
        backup_dir.mkdir(exist_ok=True)
        for src in [tex_source, pdf_source, *extras]:
            if src and src.exists() and src.parent == past_dir:
                shutil.move(str(src), str(backup_dir / src.name))

    log.info("---- summary ----")
    log.info("paired (zip+pdf): %d", stats["paired"])
    log.info("zip only:         %d", stats["zip_only"])
    log.info("pdf only (OCR):   %d", stats["pdf_only"])
    log.info("duplicate extras: %d", stats["skipped_dup"])
    log.info("no text extracted: %d", stats["no_text"])
    log.info("leftover files (unknown ext): %d", len(leftovers))
    for lf in leftovers:
        log.info("  leftover: %s", lf.name)

    if not args.apply:
        log.info("")
        log.info("DRY RUN. First 10 planned actions:")
        for desc, _slug in actions[:10]:
            log.info("  %s", desc)
        log.info("... %d total. Re-run with --apply to commit.", len(actions))
    else:
        log.info("Applied. Originals moved to %s", backup_dir)

    return 0


if __name__ == "__main__":
    sys.exit(main())
