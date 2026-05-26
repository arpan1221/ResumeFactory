"""Shared dataclasses passed between pipeline stages.

Every type that crosses a stage boundary lives here. New cross-cutting types
go here; stage-internal types stay in the stage's module.
"""

from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

# ---------- enums ----------


class Archetype(str, Enum):
    FOUNDING_ENGINEER = "founding_engineer"
    MLOPS_INFERENCE = "mlops_inference"
    RESEARCH_DS = "research_ds"
    GIS = "gis"
    CHIP_ADJACENT = "chip_adjacent"
    CIVIC_GOV = "civic_gov"
    GENERAL_AI_ENG = "general_ai_eng"


Seniority = Literal["junior", "mid", "senior", "staff", "principal"]
JobStatus = Literal["pending", "running", "complete", "failed"]
Quality = Literal["good", "degraded", "failed"]


# ---------- request / response ----------


class JobInput(BaseModel):
    """Payload to POST /generate."""

    job_description: str = Field(..., min_length=50, description="Raw JD text.")
    questions: list[str] = Field(default_factory=list)
    company: str | None = None
    role_title: str | None = None
    notes: str | None = None


class Artifacts(BaseModel):
    resume_pdf: str | None = None
    resume_tex: str | None = None
    cover_letter_pdf: str | None = None
    cover_letter_tex: str | None = None
    answers_json: str | None = None
    bundle_zip: str | None = None


class JobResult(BaseModel):
    job_id: str
    status: JobStatus
    quality: Quality | None = None
    archetype: Archetype | None = None
    ats_score: int | None = None
    fact_check_passed: bool | None = None
    faithfulness: FaithfulnessReport | None = None
    refinement_passes: int = 0
    flags: list[str] = Field(default_factory=list)
    artifacts: Artifacts = Field(default_factory=Artifacts)
    error: str | None = None


# ---------- pipeline stage outputs ----------


class ClassifierOutput(BaseModel):
    archetype: Archetype
    confidence: float = Field(..., ge=0.0, le=1.0)
    role_title: str
    company: str
    keywords: list[str]
    seniority: Seniority
    requirements: list[str] = Field(
        default_factory=list,
        description="Distinct requirements extracted from the JD (must-haves and nice-to-haves combined).",
    )


class CorpusChunk(BaseModel):
    chunk_id: str
    source_path: str
    text: str
    metadata: dict = Field(default_factory=dict)
    score: float | None = None


class RetrievalBundle(BaseModel):
    scaffold_resume: str | None = None
    scaffold_resume_path: str | None = None
    experience_chunks: list[CorpusChunk] = Field(default_factory=list)
    archetype_playbook: str = ""
    past_answer_chunks: list[CorpusChunk] = Field(default_factory=list)
    cover_letter_voice_samples: list[str] = Field(default_factory=list)
    template: str = ""


class ClaimMap(BaseModel):
    """Maps a section/bullet identifier to the chunk_ids that support it.

    The key is a stable identifier the generator emits alongside each bullet,
    e.g. 'experience.parcyl.bullet_2'. The value is the list of chunk_ids
    from the RetrievalBundle whose content backs the bullet.
    """

    mapping: dict[str, list[str]] = Field(default_factory=dict)


class GeneratedResume(BaseModel):
    tex: str
    claim_map: ClaimMap


class FactCheckReport(BaseModel):
    claims_verified: dict[str, bool] = Field(default_factory=dict)
    unsupported_claims: list[str] = Field(default_factory=list)
    prohibited_claim_flags: list[str] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.unsupported_claims and not self.prohibited_claim_flags

    @property
    def hard_failed(self) -> bool:
        """Hard fail = prohibited claim detected. Run aborts."""
        return bool(self.prohibited_claim_flags)


class BulletVerdict(BaseModel):
    """One bullet's faithfulness verdict."""

    bullet_id: str
    text: str
    tier1_passed: bool
    tier1_score: float = 0.0
    tier2_verdict: Literal["yes", "partial", "no", "skipped"] = "skipped"
    tier2_reason: str = ""
    supporting_chunk_ids: list[str] = Field(default_factory=list)


class FaithfulnessReport(BaseModel):
    """Per-bullet entailment results from `app/agents/faithfulness.py`.

    `stripped_bullet_ids` are removed before the next stage. If any are
    stripped, the orchestrator triggers one regeneration pass.
    """

    bullets_checked: int = 0
    tier2_calls: int = 0
    passing_bullet_ids: list[str] = Field(default_factory=list)
    stripped_bullet_ids: list[str] = Field(default_factory=list)
    verdicts: list[BulletVerdict] = Field(default_factory=list)

    @property
    def passed(self) -> bool:
        return not self.stripped_bullet_ids


class ATSReport(BaseModel):
    score: int = Field(..., ge=0, le=100)
    keyword_coverage: int = Field(..., ge=0, le=40)
    requirements_coverage: int = Field(..., ge=0, le=30)
    archetype_fit: int = Field(..., ge=0, le=15)
    proof_point_density: int = Field(..., ge=0, le=15)
    feedback: str
    missing_keywords: list[str] = Field(default_factory=list)


class CompileResult(BaseModel):
    pdf_path: str
    page_count: int
    log_excerpt: str
    success: bool


class ApplicationAnswer(BaseModel):
    question: str
    answer: str
    char_count: int
    shape: Literal["behavioral", "fit", "technical", "other"]
    source_chunks: list[str] = Field(default_factory=list)


class GenerationLog(BaseModel):
    """Per-job audit log written to disk alongside artifacts."""

    job_id: str
    input: JobInput
    classifier: ClassifierOutput | None = None
    retrieval_chunk_count: int = 0
    scaffold_used: str | None = None
    generations: list[dict] = Field(default_factory=list)
    fact_checks: list[dict] = Field(default_factory=list)
    ats_reports: list[dict] = Field(default_factory=list)
    compile_attempts: list[dict] = Field(default_factory=list)
    total_cost_usd: float = 0.0
    total_duration_s: float = 0.0


# Resolve forward references (JobResult uses FaithfulnessReport defined below it).
JobResult.model_rebuild()
