"""Stage 9: application question answers.

Classifies each question by shape (behavioral, fit, technical, other) and
generates an answer in the matching shape. The final resume is included
in context so answers stay consistent with what's on the resume.

Past answers for similar questions are pulled in via the retrieval bundle.
"""

from __future__ import annotations

import logging

from app.agents import _client, _prompt_loader
from app.config import get_settings
from app.errors import GenerationError
from app.schemas import ApplicationAnswer, ClassifierOutput, JobInput, RetrievalBundle

log = logging.getLogger(__name__)


def answer(
    questions: list[str],
    payload: JobInput,
    classifier_output: ClassifierOutput,
    bundle: RetrievalBundle,
    resume_tex: str,
) -> list[ApplicationAnswer]:
    """Answer each application question.

    Done in a single LLM call because the questions share context. If we
    later see that single-call answers drift in voice across questions,
    split into per-question calls.
    """
    settings = get_settings()
    past_answers_section = "\n\n".join(
        f"### past answer (similar archetype)\n{c.text}" for c in bundle.past_answer_chunks
    ) or "(no past answers available)"

    system = _prompt_loader.load_system_blocks("application_questions")
    role = classifier_output.role_title
    company = classifier_output.company
    user_content = f"""Answer the following job-application questions for {role} at {company}.

QUESTIONS:
{chr(10).join(f'  {i+1}. {q}' for i, q in enumerate(questions))}

JOB DESCRIPTION:
{payload.job_description}

FINAL RESUME (use only facts present here, stay consistent with the resume's framing):
{resume_tex}

PAST ANSWERS FOR REFERENCE VOICE:
{past_answers_section}

Return a JSON object with a single field "answers", a list of objects with:
  "question": original question text,
  "answer": the answer (no em dashes; respect any character hints in the question),
  "char_count": int,
  "shape": one of "behavioral", "fit", "technical", "other",
  "source_chunks": list of chunk_ids or resume sections backing the answer.

No prose outside the JSON.
"""

    resp = _client.call(
        model=settings.anthropic_model_generation,
        system=system,
        messages=[{"role": "user", "content": user_content}],
        max_tokens=4096,
        temperature=0.4,
    )
    try:
        data = _client.parse_json_response(_client.extract_text(resp))
    except ValueError as exc:
        raise GenerationError(f"application_questions returned invalid JSON: {exc}") from exc

    return [ApplicationAnswer.model_validate(a) for a in data.get("answers", [])]
