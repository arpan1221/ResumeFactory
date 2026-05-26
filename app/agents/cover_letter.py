"""Stage 8: cover letter generation.

Uses the final resume as factual ground truth so the cover letter doesn't
contradict what's on the resume. Voice is pulled from past cover letters
in the bundle.
"""

from __future__ import annotations

import logging

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.schemas import ClassifierOutput, JobInput, RetrievalBundle

log = logging.getLogger(__name__)


def generate(
    payload: JobInput,
    classifier_output: ClassifierOutput,
    bundle: RetrievalBundle,
    resume_tex: str,
) -> str:
    """Generate a one-page cover letter .tex.

    Voice rules enforced in the prompt:
      - "Warm regards" sign-off, no exceptions
      - No em dashes
      - First person, narrative, references specific JD framing
      - Pulls phrasing patterns from past cover letter voice samples
    """
    settings = get_settings()
    voice_samples = "\n\n---\n\n".join(bundle.cover_letter_voice_samples) or "(no samples)"

    system = _prompt_loader.load_system_blocks(
        "cover_letter",
        voice_samples=voice_samples,
    )

    user_content = f"""Write a one-page LaTeX cover letter for the role below.

ROLE: {classifier_output.role_title} at {classifier_output.company}
ARCHETYPE: {classifier_output.archetype.value}

JOB DESCRIPTION:
{payload.job_description}

FINAL RESUME (use only facts present here):
{resume_tex}

USER NOTES:
{payload.notes or '(none)'}

Output the full .tex source only. No prose, no markdown fences.
"""

    resp = _client.call(
        model=settings.anthropic_model_generation,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=4096,
        temperature=0.4,
    )
    text = _client.extract_text(resp).strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines)
    return text
