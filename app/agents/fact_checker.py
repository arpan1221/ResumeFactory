"""Stage 4: fact-checking.

Verifies that every claim in the generated resume traces back to a chunk
in the retrieval bundle. Has two output channels:

  - `unsupported_claims`: soft fail. Triggers a refinement pass.
  - `prohibited_claim_flags`: HARD fail. Run aborts; no refinement saves this.
    These are the do-not-claim items from docs/user-profile.md.

Why two channels: a model that's slightly off ("said Snowflake when corpus
says Snowflake → Dagster") deserves a chance to fix itself. A model that
invents Azure deserves to be killed loudly so we know there's a prompt
problem to fix at the system level.
"""

from __future__ import annotations

import json
import logging

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.errors import GenerationError
from app.schemas import FactCheckReport, GeneratedResume, RetrievalBundle

log = logging.getLogger(__name__)


def check(resume: GeneratedResume, bundle: RetrievalBundle) -> FactCheckReport:
    """Check every claim against the retrieved chunks.

    The prompt enumerates the prohibited-claim list verbatim. The fact-checker's
    job is two passes in one call:
      1. For each entry in resume.claim_map, verify the claim against the named
         chunks. Flag unsupported.
      2. Scan the entire resume text for any phrase that hits the prohibited
         list, regardless of claim_map. This catches generator drift.
    """
    settings = get_settings()

    chunks_section = "\n\n".join(
        f"### chunk_id: {c.chunk_id}\nsource: {c.source_path}\n{c.text}"
        for c in bundle.experience_chunks
    )

    system = _prompt_loader.load_system_blocks("fact_checker")
    user_content = f"""Verify the following generated resume against the provided corpus chunks.

RESUME TEX:
{resume.tex}

CLAIM MAP (bullet identifiers → chunk_ids):
{json.dumps(resume.claim_map.mapping, indent=2)}

RETRIEVED CORPUS CHUNKS:
{chunks_section}

Return a single JSON object with three fields:
  "claims_verified": map of bullet_id to true/false,
  "unsupported_claims": list of bullet_ids (or quoted snippets if no id) that lack support,
  "prohibited_claim_flags": list of prohibited-claim names that were detected.

No prose. Just JSON.
"""

    resp = _client.call(
        model=settings.anthropic_model_generation,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=4096,
        temperature=0.0,
    )

    try:
        data = _client.parse_json_response(_client.extract_text(resp))
    except ValueError as exc:
        raise GenerationError(f"fact_checker returned invalid JSON: {exc}") from exc

    return FactCheckReport.model_validate(data)
