"""Validate the schema layer compiles and behaves."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.schemas import (
    Archetype,
    ATSReport,
    ClassifierOutput,
    FactCheckReport,
    JobInput,
)


def test_job_input_requires_jd_min_length() -> None:
    with pytest.raises(ValidationError):
        JobInput(job_description="too short")


def test_classifier_output_validates_confidence() -> None:
    with pytest.raises(ValidationError):
        ClassifierOutput(
            archetype=Archetype.FOUNDING_ENGINEER,
            confidence=1.5,
            role_title="X",
            company="Y",
            keywords=[],
            seniority="mid",
        )


def test_fact_check_report_passed_property() -> None:
    ok = FactCheckReport()
    assert ok.passed is True
    assert ok.hard_failed is False

    soft_fail = FactCheckReport(unsupported_claims=["bullet_1"])
    assert soft_fail.passed is False
    assert soft_fail.hard_failed is False

    hard_fail = FactCheckReport(prohibited_claim_flags=["azure_experience"])
    assert hard_fail.passed is False
    assert hard_fail.hard_failed is True


def test_ats_report_score_range() -> None:
    with pytest.raises(ValidationError):
        ATSReport(
            score=101,
            keyword_coverage=40,
            requirements_coverage=30,
            archetype_fit=15,
            proof_point_density=15,
            feedback="ok",
        )
    # negative not allowed
    with pytest.raises(ValidationError):
        ATSReport(
            score=-1,
            keyword_coverage=0,
            requirements_coverage=0,
            archetype_fit=0,
            proof_point_density=0,
            feedback="ok",
        )
