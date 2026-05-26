"""The pipeline orchestrator.

This is the one place that knows the full sequence of stages. Reading this
file top-to-bottom should let a human trace exactly what happens for any
job. Resist the urge to break this up into sub-orchestrators.

Stages are imported from app/agents/. Each stage is a pure function from
typed input to typed output. Stages do not know about each other.
"""

from __future__ import annotations

import logging
import time

from app import events
from app.agents import (
    application_questions,
    classifier,
    cover_letter,
    fact_checker,
    faithfulness,
    resume_generator,
    scorer,
)
from app.config import get_settings
from app.errors import FactCheckHardFail
from app.latex import compile as latex_compile
from app.retrieval import retriever
from app.schemas import (
    Artifacts,
    ClassifierOutput,
    GeneratedResume,
    JobInput,
    JobResult,
    RetrievalBundle,
)
from app.storage import persist

log = logging.getLogger(__name__)


def run_pipeline(job_id: str, payload: JobInput) -> JobResult:
    """Run the full pipeline. Returns a JobResult ready to surface via API.

    The orchestrator never raises for soft failures (low ATS score, single-pass
    fact-check misses, page overflow that gets resolved). It does raise for
    hard failures (prohibited claim, unrecoverable compile error). The API
    layer translates raised exceptions into JobResult(status="failed").
    """
    started = time.monotonic()
    flags: list[str] = []

    log.info("[%s] pipeline start", job_id)
    events.publish(job_id, "start", "pipeline starting",
                   role=payload.role_title, company=payload.company)

    # ---- Stage 1: classify ----
    events.publish(job_id, "classify", "classifying job description")
    cls = classifier.classify(payload.job_description, notes=payload.notes)
    log.info("[%s] archetype=%s confidence=%.2f", job_id, cls.archetype, cls.confidence)
    events.publish(job_id, "classify_done", f"archetype={cls.archetype.value}",
                   archetype=cls.archetype.value, confidence=cls.confidence,
                   role_title=cls.role_title, company=cls.company)

    # ---- Stage 2: retrieve ----
    events.publish(job_id, "retrieve", "retrieving experience chunks + scaffold")
    bundle = retriever.retrieve(cls, payload.job_description)
    log.info(
        "[%s] retrieval: scaffold=%s experience_chunks=%d",
        job_id,
        bundle.scaffold_resume_path,
        len(bundle.experience_chunks),
    )
    scaffold = bundle.scaffold_resume_path or "none"
    events.publish(job_id, "retrieve_done",
                   f"{len(bundle.experience_chunks)} chunks, scaffold={scaffold}",
                   experience_chunks=len(bundle.experience_chunks),
                   scaffold=bundle.scaffold_resume_path)

    # ---- Stage 3: generate ----
    events.publish(job_id, "generate", "generating first-pass resume (Sonnet)")
    resume = resume_generator.generate(payload, cls, bundle)
    events.publish(job_id, "generate_done", "draft ready",
                   tex_chars=len(resume.tex),
                   bullets=len(resume.claim_map.mapping))

    return run_post_generation(
        job_id=job_id,
        payload=payload,
        cls=cls,
        bundle=bundle,
        resume=resume,
        started=started,
        flags=flags,
    )


def run_post_generation(
    *,
    job_id: str,
    payload: JobInput,
    cls: ClassifierOutput,
    bundle: RetrievalBundle,
    resume: GeneratedResume,
    started: float | None = None,
    flags: list[str] | None = None,
) -> JobResult:
    """Pipeline tail starting from a freshly drafted resume.

    Used by the sync `run_pipeline` and by the queue poller (which gets
    `resume` from the batched Anthropic response and the upstream context
    from the queue_jobs row).
    """
    settings = get_settings()
    if started is None:
        started = time.monotonic()
    if flags is None:
        flags = []

    # ---- Stages 4-6: fact-check, faithfulness gate, score, conditionally refine ----
    events.publish(job_id, "fact_check", "fact-checking claims against corpus")
    fc = fact_checker.check(resume, bundle)
    if fc.hard_failed:
        events.publish(job_id, "failed", "prohibited claim detected",
                       prohibited=fc.prohibited_claim_flags)
        raise FactCheckHardFail(fc.prohibited_claim_flags)
    events.publish(job_id, "fact_check_done",
                   f"passed={fc.passed} unsupported={len(fc.unsupported_claims)}",
                   passed=fc.passed, unsupported=fc.unsupported_claims)

    events.publish(job_id, "faithfulness", "running per-bullet faithfulness gate")
    faith = faithfulness.gate(resume, bundle)
    events.publish(job_id, "faithfulness_done",
                   f"checked={faith.bullets_checked} stripped={len(faith.stripped_bullet_ids)}",
                   bullets_checked=faith.bullets_checked,
                   stripped=faith.stripped_bullet_ids,
                   tier2_calls=faith.tier2_calls)

    events.publish(job_id, "score", "scoring ATS rubric")
    ats = scorer.score(payload.job_description, resume.tex, cls)
    events.publish(job_id, "score_done", f"ats={ats.score}",
                   ats=ats.score,
                   missing_keywords=ats.missing_keywords)
    log.info(
        "[%s] pass-1: ats=%d fact_check_passed=%s unsupported=%d "
        "faith_checked=%d faith_stripped=%d tier2=%d",
        job_id,
        ats.score,
        fc.passed,
        len(fc.unsupported_claims),
        faith.bullets_checked,
        len(faith.stripped_bullet_ids),
        faith.tier2_calls,
    )

    refinement_passes = 0
    needs_refine = (
        ats.score < settings.ats_pass_threshold
        or not fc.passed
        or not faith.passed
    )
    if needs_refine:
        log.info("[%s] running refinement pass", job_id)
        events.publish(job_id, "refine", "running refinement pass")
        # Surface stripped bullets to the refinement as unsupported_claims so
        # the generator knows exactly what to drop or rephrase.
        merged_unsupported = list(fc.unsupported_claims) + [
            f"{v.bullet_id}: {v.tier2_reason}"
            for v in faith.verdicts
            if v.bullet_id in faith.stripped_bullet_ids
        ]
        fc_for_refine = fc.model_copy(update={"unsupported_claims": merged_unsupported})
        resume = resume_generator.refine(
            previous=resume,
            payload=payload,
            classifier_output=cls,
            bundle=bundle,
            ats_feedback=ats,
            fact_check_feedback=fc_for_refine,
        )
        fc = fact_checker.check(resume, bundle)
        if fc.hard_failed:
            raise FactCheckHardFail(fc.prohibited_claim_flags)
        faith = faithfulness.gate(resume, bundle)
        ats = scorer.score(payload.job_description, resume.tex, cls)
        refinement_passes = 1
        log.info(
            "[%s] pass-2: ats=%d fact_check_passed=%s faith_stripped=%d",
            job_id,
            ats.score,
            fc.passed,
            len(faith.stripped_bullet_ids),
        )
        events.publish(job_id, "refine_done",
                       f"ats={ats.score} fc={fc.passed} stripped={len(faith.stripped_bullet_ids)}",
                       ats=ats.score, fact_check_passed=fc.passed,
                       stripped=faith.stripped_bullet_ids)
        if not faith.passed:
            flags.append(
                f"faithfulness_stripped:{','.join(faith.stripped_bullet_ids)}"
            )

    # ---- Stage 7: compile resume ----
    events.publish(job_id, "compile_resume", "compiling resume.tex with pdflatex")
    resume_compile = latex_compile.compile_with_page_check(
        tex_source=resume.tex,
        out_dir=settings.output_dir / job_id,
        name="resume",
    )
    if not resume_compile.success:
        flags.append("resume_compile_failed")
    if resume_compile.page_count != 1:
        flags.append(f"resume_page_count_{resume_compile.page_count}")
        # Future: one trim refinement pass here. For v1 we flag and ship.
    events.publish(job_id, "compile_resume_done",
                   f"success={resume_compile.success} pages={resume_compile.page_count}",
                   success=resume_compile.success,
                   pages=resume_compile.page_count)

    # ---- Stage 8: cover letter ----
    events.publish(job_id, "cover_letter", "generating cover letter (Sonnet)")
    cover_tex = cover_letter.generate(payload, cls, bundle, resume.tex)
    cover_compile = latex_compile.compile_with_page_check(
        tex_source=cover_tex,
        out_dir=settings.output_dir / job_id,
        name="cover_letter",
        max_pages=1,
    )
    if not cover_compile.success:
        flags.append("cover_letter_compile_failed")
    events.publish(job_id, "cover_letter_done",
                   f"success={cover_compile.success}",
                   success=cover_compile.success)

    # ---- Stage 9: application questions (conditional) ----
    answers = []
    if payload.questions:
        events.publish(job_id, "questions", f"answering {len(payload.questions)} questions")
        answers = application_questions.answer(
            questions=payload.questions,
            payload=payload,
            classifier_output=cls,
            bundle=bundle,
            resume_tex=resume.tex,
        )
        events.publish(job_id, "questions_done", f"{len(answers)} answers generated",
                       answers=len(answers))

    # ---- Stage 10: persist and write back ----
    events.publish(job_id, "persist", "writing artifacts to disk")
    paths = persist.save_artifacts(
        job_id=job_id,
        resume_tex=resume.tex,
        resume_pdf_path=resume_compile.pdf_path if resume_compile.success else None,
        cover_letter_tex=cover_tex,
        cover_letter_pdf_path=cover_compile.pdf_path if cover_compile.success else None,
        answers=answers,
        payload=payload,
        classifier_output=cls,
        ats_report=ats,
        fact_check_report=fc,
        refinement_passes=refinement_passes,
    )

    elapsed = time.monotonic() - started
    log.info("[%s] pipeline complete in %.1fs", job_id, elapsed)

    quality = "good" if (ats.score >= settings.ats_pass_threshold and not flags) else "degraded"

    if ats.missing_keywords:
        flags.append(f"missing_keywords:{','.join(ats.missing_keywords)}")

    events.publish(job_id, "complete",
                   f"done in {elapsed:.1f}s · ats={ats.score} quality={quality}",
                   elapsed_s=elapsed, ats=ats.score, quality=quality, flags=flags)

    return JobResult(
        job_id=job_id,
        status="complete",
        quality=quality,
        faithfulness=faith,
        archetype=cls.archetype,
        ats_score=ats.score,
        fact_check_passed=fc.passed,
        refinement_passes=refinement_passes,
        flags=flags,
        artifacts=Artifacts(
            resume_pdf=paths.get("resume_pdf"),
            resume_tex=paths.get("resume_tex"),
            cover_letter_pdf=paths.get("cover_letter_pdf"),
            cover_letter_tex=paths.get("cover_letter_tex"),
            answers_json=paths.get("answers_json"),
            bundle_zip=paths.get("bundle_zip"),
        ),
    )
