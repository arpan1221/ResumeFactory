# Architecture

## System overview

```
                     ┌──────────────────────────────────┐
                     │       iOS Shortcut / curl        │
                     │   POST /generate { JD, ... }     │
                     └────────────────┬─────────────────┘
                                      │
                                      ▼
                     ┌──────────────────────────────────┐
                     │      FastAPI (app/api/)          │
                     │   Auth, validation, job queue    │
                     └────────────────┬─────────────────┘
                                      │
                                      ▼
              ┌────────────────────── orchestrator ──────────────────────┐
              │  app/generation/orchestrator.py  (the one place that      │
              │  wires the pipeline together; nothing else calls stages)  │
              └────────────────────────┬──────────────────────────────────┘
                                       │
   ┌───────────┬───────────────┬───────┴──────────┬───────────────┬──────────────┐
   ▼           ▼               ▼                  ▼               ▼              ▼
┌────────┐ ┌─────────┐  ┌──────────────┐  ┌──────────────┐ ┌──────────────┐ ┌──────────┐
│ class- │ │retriev- │  │  resume      │  │ fact-checker │ │  ATS scorer  │ │ cover    │
│ ifier  │ │  al     │  │  generator   │  │              │ │              │ │ letter   │
│(Haiku) │ │(LanceDB)│  │  (Sonnet)    │  │  (Sonnet)    │ │  (Sonnet)    │ │ (Sonnet) │
└────────┘ └─────────┘  └──────────────┘  └──────────────┘ └──────────────┘ └──────────┘
                                                                                  │
                                                          ┌───────────────────────┤
                                                          ▼                       ▼
                                                  ┌──────────────┐       ┌────────────────┐
                                                  │ app/latex/   │       │ app-question   │
                                                  │ pdflatex     │       │ agent (Sonnet) │
                                                  └──────────────┘       └────────────────┘
                                                          │                       │
                                                          └───────────┬───────────┘
                                                                      ▼
                                                            ┌──────────────────┐
                                                            │  storage/        │
                                                            │  - write to disk │
                                                            │  - embed + index │
                                                            │  - git commit    │
                                                            └──────────────────┘
```

## Pipeline stages

Each stage is a pure function from typed input to typed output. The orchestrator owns sequencing, retries, and error handling. Stages do not know about each other.

### Stage 1 — Archetype classification

- **Module:** `app/agents/classifier.py`
- **Model:** Claude Haiku 4.5 (cheap, fast)
- **Input:** raw JD text
- **Output:** `Archetype` enum + confidence + extracted role title + extracted company name + extracted keyword list
- **Why Haiku:** classification is a small task with a small output. Sonnet is overkill and 5x the price.
- **Latency budget:** < 2s

The archetypes are listed in `corpus/archetypes/README.md`. The classifier reads each archetype's `playbook.md` frontmatter (a short description) at startup to know what's available.

### Stage 2 — Retrieval

- **Module:** `app/retrieval/retriever.py`
- **Backed by:** LanceDB on persistent disk
- **Input:** JD + archetype + extracted keywords
- **Output:** `RetrievalBundle` with:
  - `scaffold_resume`: the highest-scoring past resume for this archetype (if any)
  - `experience_chunks`: top-K bullets from `experience-vault/` ranked by hybrid score
  - `past_answer_chunks`: only populated if the request had application questions
  - `cover_letter_voice_samples`: top 2 past cover letters for this archetype
  - `template`: the LaTeX template content (always included)
- **Why a scaffold:** ten months of past resumes is the most valuable retrieval target. A close-archetype past resume becomes the structural scaffold the generator adapts, not regenerates from scratch.

### Stage 3 — Resume generation

- **Module:** `app/agents/resume_generator.py`
- **Model:** Claude Sonnet 4.6
- **Prompt caching:** system prompt + template + scaffold are cached blocks
- **Input:** `RetrievalBundle` + JD + classifier output
- **Output:** raw `.tex` content + a `ClaimMap` (each bullet annotated with the corpus chunk IDs it derives from)
- **The ClaimMap is critical**: the fact-checker uses it to verify nothing was invented.

### Stage 4 — Fact-checking

- **Module:** `app/agents/fact_checker.py`
- **Model:** Sonnet (this needs nuance, not speed)
- **Input:** generated resume text + `ClaimMap` + the retrieved corpus chunks
- **Output:** `FactCheckReport` with:
  - `claims_verified`: bullet-by-bullet pass/fail
  - `unsupported_claims`: list of bullets that have no corpus backing
  - `prohibited_claim_flags`: any hit on the hard-block list (Azure, AWS for Google, etc.)
- **Hard gate:** if `prohibited_claim_flags` is non-empty, the run fails loudly. No silent stripping.

### Stage 5 — ATS scoring

- **Module:** `app/agents/scorer.py`
- **Model:** Sonnet
- **Input:** JD + resume text + classifier output
- **Output:** `ATSReport` with a 0–100 score broken down by rubric:
  - Keyword coverage (40 pts)
  - Requirements coverage (30 pts)
  - Archetype fit (15 pts)
  - Proof-point density (15 pts)
- **Gate:** score < 85 OR any unsupported claim triggers one refinement pass with explicit feedback.

### Stage 6 — Refinement (conditional)

- **Module:** `app/agents/resume_generator.py` (same module, different entry point)
- **Triggered only if** ATS < 85 OR fact-check flagged unsupported claims
- **Hard cap:** one refinement pass. Two-pass results are returned regardless of score.
- **Input:** previous resume + scorer feedback + fact-check report + original RetrievalBundle
- **Output:** revised `.tex` + revised `ClaimMap` → re-runs through fact-checker and scorer

### Stage 7 — LaTeX compilation

- **Module:** `app/latex/compile.py`
- **Tool:** `pdflatex -interaction=nonstopmode` (run twice for references)
- **Validation:** must produce exactly one page. Two pages = failed run.
- **On overflow:** the orchestrator triggers a "trim" refinement pass with explicit instruction on which section to shrink (preferred order: Publications → Project descriptions → Experience bullets, never Education).

### Stage 8 — Cover letter generation

- **Module:** `app/agents/cover_letter.py`
- **Model:** Sonnet
- **Input:** final resume + JD + classifier output + retrieved cover letter voice samples
- **Output:** `.tex` for cover letter
- **Rules:** "Warm regards" sign-off, no em dashes, voice matched to past samples
- Compiled the same way as the resume.

### Stage 9 — Application questions (conditional)

- **Module:** `app/agents/application_questions.py`
- **Triggered only if** the request includes a `questions` array
- **Input:** each question + final resume + JD + retrieved past answers (if any) for similar questions
- **Output:** `answers.json`: list of `{ question, answer, char_count, archetype_of_answer, source_chunks }`
- **Per-question classifier first:** behavioral (STAR), fit ("why this role"), technical ("describe your X experience"), other. Each shape gets its own template.

### Stage 10 — Persistence & write-back

- **Module:** `app/storage/persist.py`
- Saves all artifacts to a job-keyed directory on disk
- Embeds the new resume's chunks into LanceDB (so it can be a scaffold for future runs)
- Commits everything to the corpus git repo (if configured) with the JD attached
- Generates signed URLs for download
- Sends push notification (if configured) — separate concern, not blocking

## Data model

All inter-stage types live in `app/schemas.py`. The most important ones:

```python
class Archetype(str, Enum):
    FOUNDING_ENGINEER = "founding_engineer"
    MLOPS_INFERENCE = "mlops_inference"
    RESEARCH_DS = "research_ds"
    GIS = "gis"
    CHIP_ADJACENT = "chip_adjacent"
    CIVIC_GOV = "civic_gov"
    GENERAL_AI_ENG = "general_ai_eng"  # fallback

class JobInput(BaseModel):
    job_description: str
    questions: list[str] = []
    company: str | None = None
    role_title: str | None = None
    notes: str | None = None

class ClassifierOutput(BaseModel):
    archetype: Archetype
    confidence: float
    role_title: str
    company: str
    keywords: list[str]
    seniority: Literal["junior", "mid", "senior", "staff", "principal"]

class CorpusChunk(BaseModel):
    chunk_id: str
    source_path: str       # e.g. "experience-vault/parcyl.md"
    text: str
    metadata: dict         # role, company, archetype tags, etc.

class RetrievalBundle(BaseModel):
    scaffold_resume: str | None       # raw .tex of best matching past resume
    experience_chunks: list[CorpusChunk]
    past_answer_chunks: list[CorpusChunk]
    cover_letter_voice_samples: list[str]
    template: str

class ClaimMap(BaseModel):
    # maps a section/bullet identifier to the corpus chunk_ids that support it
    mapping: dict[str, list[str]]

class GeneratedResume(BaseModel):
    tex: str
    claim_map: ClaimMap

class FactCheckReport(BaseModel):
    claims_verified: dict[str, bool]
    unsupported_claims: list[str]
    prohibited_claim_flags: list[str]   # hard fail if non-empty

class ATSReport(BaseModel):
    score: int
    keyword_coverage: int
    requirements_coverage: int
    archetype_fit: int
    proof_point_density: int
    feedback: str
    missing_keywords: list[str]
```

## Why these technology choices

### FastAPI

Standard for Python services. Async endpoints for the job queue. Arpan uses it daily.

### LanceDB embedded

Three reasons:
1. No separate service to deploy or pay for.
2. Persistent on a Render disk; reindex on container restart is cheap.
3. Arpan has shipped it before (Foldex, paper recommender), so productivity is immediate.

Alternative considered: DuckDB VSS. Equally valid. LanceDB chosen because its vector-first design is more battle-tested for this exact workload.

### Voyage AI for embeddings

Anthropic recommends Voyage. `voyage-3` is cheap (~$0.06/M tokens) and high quality. Avoids tying retrieval quality to whoever happens to ship the best embeddings this quarter.

### Direct Anthropic API, no Agent SDK

The Agent SDK is for agents that loop with tool use over long horizons. This pipeline is linear with a deterministic single-loop refinement step. The SDK adds complexity without benefit here.

Note: starting June 15, 2026, Agent SDK usage moves to a separate $200/month credit pool on Max subscriptions. This service uses the direct API anyway, so it bills against the user's regular API credits regardless.

### Sonnet 4.6 default, Haiku 4.5 for classification

Generation, fact-checking, and scoring need Sonnet-level reasoning. Classification is a small structured-output task where Haiku is plenty.

### Prompt caching

The system prompt (~2k tokens), the LaTeX template (~3k tokens), and the scaffold resume (~2k tokens) are stable across runs in the same archetype. Caching them brings the per-call cost down by ~70-80% on the cached portion.

### Render over Fly.io

Either works. Render chosen because:
- Native persistent disk attached to a web service (simpler than Fly volumes for this case)
- Free tier exists for getting started
- Auto-deploy from a connected GitHub repo

Render free tier limitation: services spin down after 15 minutes idle. Acceptable for personal use — the cold start is ~30s, the resume run is ~60s, total is still well under "the model is asleep" territory.

## Failure modes

- **Generator hallucinates a stack item** → fact-checker catches via prohibited-list match → run fails with explicit error.
- **Generator hallucinates a non-prohibited claim** → fact-checker flags unsupported → refinement pass triggered.
- **Resume overflows one page** → `pdflatex` succeeds but page count check fails → trim refinement pass triggered with explicit "remove publications" or "tighten X" feedback.
- **ATS score < 85** → refinement pass triggered with missing keywords.
- **Both refinement pass fails** → return whatever the second pass produced, mark the run as `quality: degraded`, surface flags to the user.
- **`pdflatex` errors out** → return the `.tex` source with the compile log, mark as `compile_failed`. The user can compile locally and see what went wrong.
- **LanceDB index empty or corrupted** → `make index` from a fresh corpus pull; the orchestrator surfaces a clear error if retrieval returns no results.

## What the API surface looks like

```
POST /generate
GET  /jobs/{job_id}
GET  /jobs/{job_id}/resume.pdf
GET  /jobs/{job_id}/cover_letter.pdf
GET  /jobs/{job_id}/answers.json
GET  /jobs/{job_id}/bundle.zip      # everything in one file
GET  /healthz
GET  /metadata                       # corpus stats: chunk count, last reindex, archetype distribution
```

Full OpenAPI schema is generated by FastAPI at `/docs`.

## Out of scope (and why)

- **Streaming generation responses.** Async job model is simpler and the wait is short enough.
- **Multiple resume templates.** One template, refined. Variants are how this turns into a maintenance burden.
- **Generating multiple resume variants for A/B testing.** Pick one, ship it. The corpus learns over time from real submissions.
- **LinkedIn JD scraping.** Paste the JD. Scraping ToS issues and brittleness outweigh the convenience.
- **Web UI beyond a single static review page.** The phone Shortcut is the primary interface.
- **Multi-tenant support.** This is one person's tool. Adding auth scaffolding for users that don't exist is wasted work.
