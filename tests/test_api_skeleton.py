"""Skeleton-level test: API surface exists and validates input."""

from __future__ import annotations

from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.schemas import Artifacts, JobResult


def test_healthz() -> None:
    client = TestClient(app)
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_generate_requires_auth(sample_jd: str) -> None:
    client = TestClient(app)
    r = client.post("/generate", json={"job_description": sample_jd})
    assert r.status_code == 401


def test_generate_validates_input() -> None:
    client = TestClient(app)
    r = client.post(
        "/generate",
        json={"job_description": "too short"},
        headers={"Authorization": "Bearer test-rf-key"},
    )
    assert r.status_code == 422


def test_generate_enqueues_and_returns_job_id(sample_jd: str) -> None:
    fake_result = JobResult(
        job_id="placeholder",
        status="complete",
        archetype=None,
        ats_score=88,
        fact_check_passed=True,
        refinement_passes=0,
        artifacts=Artifacts(),
    )
    with patch("app.api.routes.run_pipeline", return_value=fake_result) as mock_run:
        client = TestClient(app)
        r = client.post(
            "/generate",
            json={"job_description": sample_jd},
            headers={"Authorization": "Bearer test-rf-key"},
        )
        assert r.status_code == 202
        body = r.json()
        assert "job_id" in body
        # background task should have been triggered
        mock_run.assert_called_once()


def test_get_job_404_for_unknown_id() -> None:
    client = TestClient(app)
    r = client.get(
        "/jobs/nonexistent",
        headers={"Authorization": "Bearer test-rf-key"},
    )
    assert r.status_code == 404
