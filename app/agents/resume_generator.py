"""Stages 3 + 6: resume generation and refinement.

The generator produces a `.tex` file plus a ClaimMap that annotates each
section/bullet with the corpus chunk_ids that back it. The fact-checker
relies on this map.

Refinement uses the previous result, the ATS report, and the fact-check
report to produce a targeted revision. Capped at one pass by the
orchestrator.
"""

from __future__ import annotations

import logging

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.errors import GenerationError
from app.schemas import (
    ATSReport,
    ClaimMap,
    ClassifierOutput,
    FactCheckReport,
    GeneratedResume,
    JobInput,
    RetrievalBundle,
)

log = logging.getLogger(__name__)


def generate(
    payload: JobInput,
    classifier_output: ClassifierOutput,
    bundle: RetrievalBundle,
) -> GeneratedResume:
    """First-pass resume generation.

    The prompt is structured so that the bulk (system rules, prohibited list,
    LaTeX template, scaffold resume) is cached. The variable per-call portion
    is the JD, the retrieved chunks, and the archetype playbook.
    """
    settings = get_settings()

    system = _prompt_loader.load_system_blocks(
        "resume_generator",
        template=bundle.template,
        scaffold_resume=bundle.scaffold_resume or "(no scaffold available)",
        archetype_playbook=bundle.archetype_playbook,
    )

    user_content = _build_user_prompt(payload, classifier_output, bundle)
    return _generate_with_user(system, user_content, settings.anthropic_model_generation)


def build_batch_params(
    payload: JobInput,
    classifier_output: ClassifierOutput,
    bundle: RetrievalBundle,
) -> dict:
    """Return the Anthropic `params` dict for batching this job's resume generation.

    Used by the queue worker (Phase 12). Mirrors `generate()` exactly so the
    sync and batched paths produce identical drafts for the same inputs.
    """
    settings = get_settings()
    system = _prompt_loader.load_system_blocks(
        "resume_generator",
        template=bundle.template,
        scaffold_resume=bundle.scaffold_resume or "(no scaffold available)",
        archetype_playbook=bundle.archetype_playbook,
    )
    user_content = _build_user_prompt(payload, classifier_output, bundle)
    return _client.build_message_params(
        model=settings.anthropic_model_generation,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=8192,
        temperature=0.3,
    )


def parse_resume_response(raw_text: str) -> GeneratedResume:
    """Parse the JSON-shaped resume generator response. Public so the batch
    poller can use the same parser the sync path uses."""
    try:
        data = _client.parse_json_response(raw_text)
    except ValueError as exc:
        raise GenerationError(f"resume generator returned invalid JSON: {exc}") from exc
    tex = data.get("tex")
    claim_map_raw = data.get("claim_map", {})
    if not isinstance(tex, str) or not tex.strip():
        raise GenerationError("resume generator missing 'tex' field")
    if not isinstance(claim_map_raw, dict):
        raise GenerationError("resume generator returned non-dict 'claim_map'")
    return GeneratedResume(tex=tex, claim_map=ClaimMap(mapping=claim_map_raw))


def refine(
    previous: GeneratedResume,
    payload: JobInput,
    classifier_output: ClassifierOutput,
    bundle: RetrievalBundle,
    ats_feedback: ATSReport,
    fact_check_feedback: FactCheckReport,
) -> GeneratedResume:
    """Refinement pass.

    Includes the previous generation and structured feedback from the scorer
    and fact-checker. The system prompt is the same as the generator's, so
    cache hits still apply.
    """
    settings = get_settings()

    system = _prompt_loader.load_system_blocks(
        "resume_generator",
        template=bundle.template,
        scaffold_resume=bundle.scaffold_resume or "(no scaffold available)",
        archetype_playbook=bundle.archetype_playbook,
    )

    user_content = (
        _build_user_prompt(payload, classifier_output, bundle)
        + "\n\nPREVIOUS ATTEMPT (revise this, do not start from scratch):\n"
        + previous.tex
        + "\n\nATS SCORER FEEDBACK:\n"
        + ats_feedback.feedback
        + f"\nMissing keywords: {', '.join(ats_feedback.missing_keywords) or 'none'}"
        + "\n\nFACT-CHECKER FEEDBACK:\n"
    )
    if fact_check_feedback.unsupported_claims:
        user_content += (
            "Unsupported claims that must be removed or rephrased to match corpus:\n"
            + "\n".join(f"  - {c}" for c in fact_check_feedback.unsupported_claims)
        )
    else:
        user_content += "(no fact-check issues; focus on the ATS feedback above)"

    user_content += (
        '\n\nRESPOND WITH ONLY THE JSON OBJECT — no preamble, no reasoning, no markdown fences. '
        'Start your response with `{` and end with `}`. Same schema as before: '
        '{"tex": "...", "claim_map": {...}}.'
    )

    return _generate_with_user(system, user_content, settings.anthropic_model_generation)


def _build_user_prompt(
    payload: JobInput,
    cls: ClassifierOutput,
    bundle: RetrievalBundle,
) -> str:
    chunks_section = "\n\n".join(
        f"### chunk_id: {c.chunk_id}\nsource: {c.source_path}\n{c.text}"
        for c in bundle.experience_chunks
    )
    return f"""Generate a tailored, single-page LaTeX resume for the following role.

ROLE: {cls.role_title}
COMPANY: {cls.company}
ARCHETYPE: {cls.archetype.value}
SENIORITY: {cls.seniority}

JOB DESCRIPTION:
{payload.job_description}

JD KEYWORDS (favor coverage of these):
{', '.join(cls.keywords)}

JD REQUIREMENTS:
{chr(10).join('  - ' + r for r in cls.requirements)}

RETRIEVED EXPERIENCE CHUNKS (your ONLY source of factual claims):
{chunks_section}

USER NOTES (optional hints):
{payload.notes or '(none)'}

Output format: a single JSON object with two fields:
  "tex": the full .tex source (string), and
  "claim_map": an object mapping bullet identifiers (e.g. "experience.parcyl.bullet_1")
               to the list of chunk_ids that support each bullet.

No prose outside the JSON. No markdown fences. Just the JSON object.
"""


def _generate_with_user(system: list[dict], user_content: str, model: str) -> GeneratedResume:
    resp = _client.call(
        model=model,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=8192,
        temperature=0.3,
    )
    return parse_resume_response(_client.extract_text(resp))


