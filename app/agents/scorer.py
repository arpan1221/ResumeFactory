"""Stage 5: ATS / quality scoring.

Returns a structured rubric report. The orchestrator gates refinement on
the `score` field; the `missing_keywords` and `feedback` fields are fed
to the refinement pass to make it specific.
"""

from __future__ import annotations

import logging

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.errors import GenerationError
from app.schemas import ATSReport, ClassifierOutput

log = logging.getLogger(__name__)


def score(job_description: str, resume_tex: str, classifier_output: ClassifierOutput) -> ATSReport:
    """Score a resume against a JD.

    Rubric (must sum to 100):
      - keyword_coverage    : 0-40  (fraction of JD keywords that appear meaningfully in the resume)
      - requirements_coverage: 0-30 (fraction of JD requirements addressed by a bullet)
      - archetype_fit       : 0-15  (does the resume lead with archetype-appropriate proof points?)
      - proof_point_density : 0-15  (are bullets concrete with metrics, or vague?)
    """
    settings = get_settings()
    system = _prompt_loader.load_system_blocks("scorer")
    user_content = f"""Score the following resume against the job description.

JOB DESCRIPTION:
{job_description}

DETECTED ARCHETYPE: {classifier_output.archetype.value}
DETECTED KEYWORDS: {', '.join(classifier_output.keywords)}
DETECTED REQUIREMENTS:
{chr(10).join('  - ' + r for r in classifier_output.requirements)}

RESUME TEX:
{resume_tex}

Return a JSON object with these fields:
  "score": int 0-100,
  "keyword_coverage": int 0-40,
  "requirements_coverage": int 0-30,
  "archetype_fit": int 0-15,
  "proof_point_density": int 0-15,
  "feedback": string (3-5 sentences of specific, actionable feedback),
  "missing_keywords": list of strings (JD keywords NOT present in the resume)

No prose outside the JSON.
"""

    resp = _client.call(
        model=settings.anthropic_model_generation,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=1024,
        temperature=0.0,
    )
    try:
        data = _client.parse_json_response(_client.extract_text(resp))
    except ValueError as exc:
        raise GenerationError(f"scorer returned invalid JSON: {exc}") from exc

    report = ATSReport.model_validate(data)
    # Sanity check: components must sum to score (within tolerance for model arithmetic).
    components = (
        report.keyword_coverage
        + report.requirements_coverage
        + report.archetype_fit
        + report.proof_point_density
    )
    if abs(components - report.score) > 5:
        log.warning(
            "scorer arithmetic off: components=%d reported_total=%d", components, report.score
        )
    return report


