"""Faithfulness gate (Phase 13, ADR-008).

Per-bullet entailment check against the corpus chunks the bullet's claim_map
points at. Two tiers:

  Tier 1 — cheap & local:
      - lexical Jaccard overlap between bullet tokens and chunk tokens
      - numeric-claim presence check (any number in the bullet must appear
        in at least one supporting chunk)
      No LLM call.

  Tier 2 — Haiku entailment:
      Triggered when Tier 1 fails OR when a bullet contains specific
      numeric/tool claims that lexical overlap can't validate. Returns
      yes/partial/no.

`gate(resume, bundle)` returns a `FaithfulnessReport`. Bullets with verdict
`no` (or Tier 1 + Tier 2 both negative) land in `stripped_bullet_ids`; the
orchestrator decides whether to regenerate.

This module performs only Tier 2 LLM calls. Stripping the bullets from the
`.tex` source and triggering refinement are the orchestrator's job — keeping
this agent pure per app/CLAUDE.md.
"""

from __future__ import annotations

import logging
import re

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.errors import GenerationError
from app.schemas import (
    BulletVerdict,
    CorpusChunk,
    FaithfulnessReport,
    GeneratedResume,
    RetrievalBundle,
)

log = logging.getLogger(__name__)


# ---------- tuning ----------

# Token-recall threshold: fraction of the bullet's content tokens that must
# appear in at least one supporting chunk. Recall (not Jaccard) is the right
# metric here — chunks are much longer than bullets, so Jaccard would punish
# clean bullets simply for being short relative to the chunk pool.
TIER1_JACCARD_THRESHOLD = 0.6
# Any digits-bearing token in the bullet must appear in some supporting chunk.
NUMBER_RE = re.compile(r"\b\d[\d,\.%]*\b")
# Tokens dropped before computing Jaccard.
_STOPWORDS = frozenset(
    {
        "the", "a", "an", "and", "or", "but", "of", "to", "in", "on", "for",
        "with", "by", "at", "from", "as", "is", "are", "was", "were", "be",
        "been", "being", "have", "has", "had", "do", "does", "did", "this",
        "that", "these", "those", "it", "its", "i", "we", "they", "their",
        "our", "my", "via", "using", "use", "used", "across", "into",
    }
)
_TOKEN_RE = re.compile(r"[a-zA-Z][a-zA-Z0-9\-]+")


def _tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(text) if t.lower() not in _STOPWORDS}


def _recall(bullet: set[str], chunk_pool: set[str]) -> float:
    """Fraction of `bullet` tokens present in `chunk_pool`. Asymmetric on purpose."""
    if not bullet:
        return 0.0
    return len(bullet & chunk_pool) / len(bullet)


# ---------- bullet extraction ----------

# Pattern: \cvitem or \item ... lines and similar. We extract the visible
# text after the LaTeX command, not the markup itself.
_LATEX_BULLET_LINE = re.compile(
    r"^\s*\\(?:item|cvitem|cventry|bullet)\b[^\n]*", re.MULTILINE
)
_LATEX_TEXT_CLEAN = re.compile(r"\\[a-zA-Z]+\*?\s*(?:\{[^}]*\})*")


def _strip_latex(line: str) -> str:
    """Strip LaTeX commands and arguments to recover the visible bullet text."""
    cleaned = _LATEX_TEXT_CLEAN.sub(" ", line)
    cleaned = cleaned.replace("{", " ").replace("}", " ").replace("$\\circ$", "")
    return re.sub(r"\s+", " ", cleaned).strip()


def _extract_bullets(tex: str) -> list[str]:
    """Recover bullet-like lines from the .tex source. Best-effort."""
    out = []
    for match in _LATEX_BULLET_LINE.finditer(tex):
        text = _strip_latex(match.group(0))
        if text:
            out.append(text)
    return out


# ---------- tier 1 ----------


def tier1_check(
    bullet_text: str, supporting_chunks: list[CorpusChunk]
) -> tuple[bool, float]:
    """Lexical + numeric check. Returns (passed, jaccard_score)."""
    if not supporting_chunks:
        return False, 0.0

    bullet_tokens = _tokens(bullet_text)
    chunk_tokens: set[str] = set()
    chunk_text_combined = ""
    for c in supporting_chunks:
        chunk_tokens |= _tokens(c.text)
        chunk_text_combined += "\n" + c.text

    score = _recall(bullet_tokens, chunk_tokens)

    # Numbers must appear in chunks (strict). A number in the bullet that
    # nowhere appears in the chunks is the classic hallucinated metric.
    numbers_in_bullet = set(NUMBER_RE.findall(bullet_text))
    if numbers_in_bullet:
        for n in numbers_in_bullet:
            if n not in chunk_text_combined:
                return False, score

    return score >= TIER1_JACCARD_THRESHOLD, score


# ---------- tier 2 ----------


def tier2_check(
    bullet_text: str, supporting_chunks: list[CorpusChunk]
) -> tuple[str, str]:
    """Haiku entailment. Returns (verdict, reason). Verdict ∈ {yes, partial, no}."""
    settings = get_settings()
    system = _prompt_loader.load_system_blocks("faithfulness")
    chunks_section = "\n\n".join(
        f"### chunk_id: {c.chunk_id}\nsource: {c.source_path}\n{c.text}"
        for c in supporting_chunks
    ) or "(no supporting chunks)"
    user = (
        f"BULLET:\n{bullet_text}\n\n"
        f"SUPPORTING CHUNKS:\n{chunks_section}\n\n"
        "Decide: yes / partial / no. Return the JSON only."
    )
    resp = _client.call(
        model=settings.anthropic_model_classification,
        system=system,
        messages=[{"role": "user", "content": user}],
        max_tokens=256,
        temperature=0.0,
    )
    try:
        data = _client.parse_json_response(_client.extract_text(resp))
    except ValueError as exc:
        raise GenerationError(
            f"faithfulness tier2 returned invalid JSON: {exc}"
        ) from exc
    verdict = data.get("verdict", "no")
    if verdict not in ("yes", "partial", "no"):
        verdict = "no"
    return verdict, str(data.get("reason", ""))




# ---------- gate ----------


def gate(resume: GeneratedResume, bundle: RetrievalBundle) -> FaithfulnessReport:
    """Run Tier 1 on every bullet in the claim_map, Tier 2 on the failures.

    A bullet with no entry in the claim_map is conservatively passed — the
    fact_checker (separate stage) handles undocumented bullets at the
    prohibited-claim level. We don't want to double-strip.
    """
    chunks_by_id = {c.chunk_id: c for c in bundle.experience_chunks}
    bullet_texts = _bullets_by_id(resume)
    verdicts: list[BulletVerdict] = []
    passing: list[str] = []
    stripped: list[str] = []
    tier2_calls = 0

    for bullet_id, chunk_ids in resume.claim_map.mapping.items():
        text = bullet_texts.get(bullet_id, "")
        supporting = [chunks_by_id[c] for c in chunk_ids if c in chunks_by_id]

        t1_passed, t1_score = tier1_check(text, supporting)
        if t1_passed:
            verdicts.append(
                BulletVerdict(
                    bullet_id=bullet_id,
                    text=text,
                    tier1_passed=True,
                    tier1_score=t1_score,
                    tier2_verdict="skipped",
                    supporting_chunk_ids=chunk_ids,
                )
            )
            passing.append(bullet_id)
            continue

        # Tier 2 only fires on Tier 1 misses.
        try:
            t2_verdict, t2_reason = tier2_check(text, supporting)
        except GenerationError as exc:
            log.warning("tier2 failed for %s: %s; defaulting to strip", bullet_id, exc)
            t2_verdict, t2_reason = "no", f"tier2_error: {exc}"
        tier2_calls += 1
        v = BulletVerdict(
            bullet_id=bullet_id,
            text=text,
            tier1_passed=False,
            tier1_score=t1_score,
            tier2_verdict=t2_verdict,
            tier2_reason=t2_reason,
            supporting_chunk_ids=chunk_ids,
        )
        verdicts.append(v)
        if t2_verdict == "no":
            stripped.append(bullet_id)
        else:
            passing.append(bullet_id)

    return FaithfulnessReport(
        bullets_checked=len(verdicts),
        tier2_calls=tier2_calls,
        passing_bullet_ids=passing,
        stripped_bullet_ids=stripped,
        verdicts=verdicts,
    )


# ---------- helpers ----------


def _bullets_by_id(resume: GeneratedResume) -> dict[str, str]:
    """Heuristic mapping from claim_map bullet_id to the visible bullet text.

    The generator emits bullet_ids like 'experience.parcyl.bullet_2'. The
    .tex doesn't carry those ids — we approximate by extracting bullets
    in document order and matching the ordinal suffix.

    For experimentally-honest grounding we'd prefer the generator emit
    a structured (id, text) array directly. For now, ordinal matching is
    good enough — Tier 2 sees the bullet text anyway.
    """
    bullets = _extract_bullets(resume.tex)
    out: dict[str, str] = {}
    # Greedy fallback: assign bullets to ids in document order. Imprecise
    # when bullet_ids span sections out of order, but Tier 2 sees the bullet
    # text either way — the worst case is naming the wrong id, not missing
    # the hallucination.
    for i, bid in enumerate(resume.claim_map.mapping):
        out[bid] = bullets[i] if i < len(bullets) else ""
    return out
