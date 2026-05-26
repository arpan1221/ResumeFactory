"""Stage 1: archetype classification.

Takes a job description, returns the role archetype, extracted metadata,
and a keyword list for downstream retrieval and scoring.

Uses Haiku because this is a small structured-output task and Sonnet's
reasoning ability is unnecessary here.
"""

from __future__ import annotations

import logging

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.errors import GenerationError
from app.schemas import ClassifierOutput

log = logging.getLogger(__name__)


def classify(job_description: str, notes: str | None = None) -> ClassifierOutput:
    """Classify a JD into an archetype and extract metadata.

    Implementation steps for the real version:
      1. Load the classifier prompt (cached blocks: archetype definitions).
      2. Call Haiku with structured-output instructions (JSON).
      3. Parse, validate against ClassifierOutput schema.
      4. If confidence < 0.5, log a warning. Don't fail; downstream retrieval
         can still work, just with weaker archetype routing.
    """
    settings = get_settings()
    system = _prompt_loader.load_system_blocks("classifier")
    user_content = f"Job description:\n\n{job_description}"
    if notes:
        user_content += f"\n\nAdditional notes from the user:\n{notes}"
    user_content += (
        "\n\nRespond with a single JSON object matching the schema in the system prompt. "
        "No prose, no markdown, just the JSON."
    )

    resp = _client.call(
        model=settings.anthropic_model_classification,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=1024,
        temperature=0.0,
    )

    try:
        data = _client.parse_json_response(_client.extract_text(resp))
    except ValueError as exc:
        raise GenerationError(f"classifier returned invalid JSON: {exc}") from exc

    return ClassifierOutput.model_validate(data)
