"""Faithfulness gate (Phase 13, ADR-008) — tier 1 + tier 2 + gate behavior."""

from __future__ import annotations

import pytest

from app.agents import faithfulness
from app.schemas import ClaimMap, CorpusChunk, GeneratedResume, RetrievalBundle

# ---------- fixtures ----------


def _chunk(chunk_id: str, text: str) -> CorpusChunk:
    return CorpusChunk(chunk_id=chunk_id, source_path=f"corpus/{chunk_id}.md", text=text)


PARCYL_CHUNKS = [
    _chunk(
        "parcyl-rag",
        "Built a retrieval-augmented generation pipeline at Parcyl using LanceDB "
        "and DuckDB, reducing query latency from 2s to 400ms. Stack is NestJS/TypeScript "
        "on the backend and React on the frontend.",
    ),
    _chunk(
        "parcyl-stack",
        "Parcyl backend services are TypeScript with NestJS. Frontend is React, "
        "deployed on Vercel. No A/B testing infrastructure exists at Parcyl.",
    ),
]


# ---------- tier 1 ----------


def test_tier1_passes_grounded_bullet() -> None:
    bullet = "Built a RAG pipeline at Parcyl with LanceDB and DuckDB, cutting latency."
    passed, score = faithfulness.tier1_check(bullet, PARCYL_CHUNKS)
    assert passed is True
    assert score > faithfulness.TIER1_JACCARD_THRESHOLD


def test_tier1_flags_hallucinated_tech() -> None:
    bullet = "Built RAG with Qdrant and PostgreSQL on Azure Functions."
    passed, score = faithfulness.tier1_check(bullet, PARCYL_CHUNKS)
    # Low overlap: only "with" / "rag" — almost everything else is fabricated.
    assert passed is False
    assert score < faithfulness.TIER1_JACCARD_THRESHOLD


def test_tier1_flags_hallucinated_number() -> None:
    # The chunk says "2s to 400ms" — a "75%" number is not present anywhere.
    bullet = "Reduced query latency by 75% via LanceDB and DuckDB pipeline at Parcyl."
    passed, _ = faithfulness.tier1_check(bullet, PARCYL_CHUNKS)
    assert passed is False


def test_tier1_passes_matching_number() -> None:
    bullet = "Reduced query latency from 2s to 400ms with LanceDB at Parcyl."
    passed, _ = faithfulness.tier1_check(bullet, PARCYL_CHUNKS)
    assert passed is True


def test_tier1_no_chunks_fails() -> None:
    passed, score = faithfulness.tier1_check("anything", [])
    assert passed is False
    assert score == 0.0


# ---------- gate ----------


def test_gate_passes_clean_resume(monkeypatch: pytest.MonkeyPatch) -> None:
    # Should never reach tier2 — error if it does.
    monkeypatch.setattr(
        faithfulness,
        "tier2_check",
        lambda *_a, **_k: pytest.fail("tier2 must not run on clean bullets"),
    )

    tex = r"""
    \item Built a RAG pipeline at Parcyl using LanceDB and DuckDB.
    \item Reduced query latency from 2s to 400ms.
    """
    resume = GeneratedResume(
        tex=tex,
        claim_map=ClaimMap(
            mapping={
                "experience.parcyl.bullet_1": ["parcyl-rag"],
                "experience.parcyl.bullet_2": ["parcyl-rag"],
            }
        ),
    )
    bundle = RetrievalBundle(experience_chunks=PARCYL_CHUNKS)
    report = faithfulness.gate(resume, bundle)
    assert report.bullets_checked == 2
    assert report.tier2_calls == 0
    assert report.stripped_bullet_ids == []
    assert report.passed is True


def test_gate_strips_hallucinated_bullet(monkeypatch: pytest.MonkeyPatch) -> None:
    # Tier 1 will fail on the hallucinated bullet; tier 2 says "no" → strip.
    calls = {"n": 0}

    def fake_tier2(bullet_text: str, _chunks):
        calls["n"] += 1
        if "Azure" in bullet_text or "Qdrant" in bullet_text:
            return "no", "Azure and Qdrant are not in the chunks"
        return "yes", "supported"

    monkeypatch.setattr(faithfulness, "tier2_check", fake_tier2)

    tex = r"""
    \item Built a RAG pipeline at Parcyl using Qdrant and Azure Functions.
    \item Built a RAG pipeline at Parcyl using LanceDB and DuckDB.
    """
    resume = GeneratedResume(
        tex=tex,
        claim_map=ClaimMap(
            mapping={
                "experience.parcyl.bullet_1": ["parcyl-rag", "parcyl-stack"],
                "experience.parcyl.bullet_2": ["parcyl-rag"],
            }
        ),
    )
    bundle = RetrievalBundle(experience_chunks=PARCYL_CHUNKS)
    report = faithfulness.gate(resume, bundle)

    assert "experience.parcyl.bullet_1" in report.stripped_bullet_ids
    assert "experience.parcyl.bullet_2" not in report.stripped_bullet_ids
    assert report.passed is False
    # Tier 2 should fire only for the failed bullet.
    assert report.tier2_calls == 1
    assert calls["n"] == 1


def test_gate_tier2_partial_counts_as_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """`partial` is not a strip — it goes through with a degraded marker upstream."""
    monkeypatch.setattr(
        faithfulness, "tier2_check", lambda *_a, **_k: ("partial", "metric not exact")
    )
    # Use a bullet with low overlap so tier1 fails and tier2 runs.
    tex = r"\item Foo bar baz unrelated text."
    resume = GeneratedResume(
        tex=tex,
        claim_map=ClaimMap(mapping={"experience.x.bullet_1": ["parcyl-rag"]}),
    )
    bundle = RetrievalBundle(experience_chunks=PARCYL_CHUNKS)
    report = faithfulness.gate(resume, bundle)
    assert report.stripped_bullet_ids == []
    assert report.passed is True
    assert report.tier2_calls == 1
