# CLAUDE.md — Resume Factory

> **Read this file before doing anything in this repo.** It sets the rules of the road. Specific subsystems have their own `CLAUDE.md` files; this one covers project-wide invariants.

## What this project is

A personal resume + cover letter + application-question generation service for **Arpan Nookala**. Takes a job description (and optional application questions) as input, produces a tailored single-page LaTeX resume, cover letter, and answers to common application questions in seconds, grounded strictly in his real experience.

The full design rationale lives in [`docs/architecture.md`](docs/architecture.md). The product spec lives in [`docs/product-spec.md`](docs/product-spec.md). The user (Arpan) and his constraints live in [`docs/user-profile.md`](docs/user-profile.md).

**Read those three before writing any code in this repo.**

## What this project is not

- A general-purpose resume tool for anyone. It is hard-coded to one person's voice, history, and rules.
- A conversational agent. It is a request-in, artifact-out pipeline.
- A SaaS product. It is a personal tool. No multi-tenancy, no auth beyond a single API key, no user model.
- A learning chatbot. The corpus is curated by the user, not learned from conversation.

## Non-negotiable invariants

These are absolute. Violating any of these is a bug, regardless of how good the output looks.

1. **Authenticity gate.** Every claim in any generated artifact (resume bullet, cover letter sentence, application answer) must trace back to a chunk in the retrieved corpus. The fact-check pass is a hard gate, not a suggestion. If a generation introduces an unsupported claim, regenerate or strip it — never let it ship.

2. **No fabrication of stack details.** Specific known-prohibited claims (do not let the model invent these):
   - Azure production experience anywhere
   - Microsoft ecosystem (Entra ID, Graph API) anywhere
   - Energy industry background anywhere
   - A/B testing at Parcyl/Syndnet or Google
   - AWS for the Google/DKSH role (it was GCP only)
   - Qdrant or PostGIS at Parcyl (DuckDB only)
   - LLM work at the RUCI Lab (traditional statistical ML only)
   - Parcyl backend in Python/FastAPI (it is NestJS/TypeScript)
   - Parcyl frontend in Next.js (it is React)
   - ChatMap with a separate FastAPI backend (it is Next.js API routes)

3. **Single-page output.** The compiled resume PDF must be exactly one page. Two pages is a failed run. If content overflows, the generator must trim — preferred trim order: Publications section → reduce project descriptions → tighten experience bullets.

4. **No em dashes anywhere.** Not in resumes, not in cover letters, not in application answers. Use commas, colons, or periods. This is a hard formatting rule.

5. **Sign-off is "Warm regards"** in cover letters. Not "Best," not "Sincerely," not "Cheers."

6. **Preferred action verbs:** Architected, Orchestrated, Instrumented, Constructed, Enforced, Deployed. Avoid "Built" and "Developed" except where genuinely necessary. Do not over-repeat the same verb across bullets in one entry.

7. **Education must always be fully visible** on the resume. It is never the section that gets trimmed.

8. **Date format and layout follow the LaTeX template exactly.** See [`corpus/templates/CLAUDE.md`](corpus/templates/CLAUDE.md) for the template rules. The template uses `paracol`, `$\circ$` bullets, 11pt font, blue hyperlinks via `primaryColor RGB{0, 79, 144}`, and tight spacing.

## High-level pipeline

```
JD (+ optional questions) → archetype classifier → retrieval (LanceDB)
  → resume generator → fact-checker → ATS scorer
  → conditional refinement (max 1 loop) → LaTeX compile → PDF
  → cover letter generator → application-question agent (if questions present)
  → write-back to corpus + git commit → notification with download links
```

Each stage is its own module under `app/`. Stages communicate through typed dataclasses defined in `app/schemas.py`.

## Repository map

```
resume-factory/
├── CLAUDE.md                     ← you are here
├── README.md                     ← human-facing project intro
├── docs/                         ← architecture, product spec, user profile, decisions log
│   ├── architecture.md
│   ├── product-spec.md
│   ├── user-profile.md
│   ├── decisions.md              ← ADRs
│   └── runbook.md                ← operational notes
├── app/                          ← all service code
│   ├── CLAUDE.md                 ← rules for code in app/
│   ├── main.py                   ← FastAPI entrypoint
│   ├── config.py                 ← env + settings
│   ├── schemas.py                ← Pydantic models shared across stages
│   ├── agents/                   ← LLM-calling functions (one per pipeline stage)
│   ├── retrieval/                ← LanceDB, embeddings, chunking
│   ├── generation/               ← orchestrator that wires stages together
│   ├── latex/                    ← .tex assembly + pdflatex compile
│   ├── storage/                  ← persistence, git write-back
│   └── api/                      ← FastAPI routes
├── corpus/                       ← the source of truth
│   ├── CLAUDE.md                 ← rules for corpus content
│   ├── experience-vault/         ← canonical experience bullets (markdown)
│   ├── past-resumes/             ← every resume ever generated, with metadata
│   ├── past-cover-letters/
│   ├── past-answers/             ← application-question answers
│   ├── archetypes/               ← role-archetype playbooks
│   └── templates/                ← LaTeX template + format rules
├── tests/
├── scripts/                      ← one-off utilities (reindex, backfill, etc.)
├── docs/                         ← (covered above)
└── .github/workflows/            ← CI
```

## How to work in this repo

When Claude Code (or any agent) is working in this repo, follow these rules:

- **Read the relevant `CLAUDE.md` first.** Each major subdirectory has one. They override this file for subdirectory-specific rules.
- **Never add a dependency without justifying it in `docs/decisions.md`.** This project deliberately keeps the dependency surface small.
- **Never call an LLM outside `app/agents/`.** All LLM calls go through that module, which handles prompt caching, retries, and observability.
- **Never write to the corpus from generation code.** Write-back is its own stage in `app/storage/`, runs only after a successful pipeline run, and is traceable in git history.
- **Prompts live in `app/prompts/` as markdown files**, not as Python string literals. The agent modules load them. This keeps prompts reviewable and diff-able.
- **Tests are not optional for the orchestrator or the fact-checker.** Other modules can be tested as time permits.

## Local development

```bash
# First-time setup
cp .env.example .env  # then fill in keys
uv sync               # or: pip install -e .
make index            # build LanceDB index from corpus/
make dev              # run FastAPI with reload
```

See [`docs/runbook.md`](docs/runbook.md) for the full setup, including LaTeX installation and Render deployment.

## API surface

One real endpoint:

```
POST /generate
{
  "job_description": "...",          // required, raw text or URL
  "questions": ["Why are you...", ...],  // optional
  "company": "...",                  // optional, inferred from JD if omitted
  "role_title": "...",               // optional, inferred if omitted
  "notes": "..."                     // optional, freeform hints from the user
}
→ 202 Accepted with job_id

GET /jobs/{job_id}
→ status + download URLs when complete
```

Plus health/metadata endpoints. Full spec in [`docs/architecture.md`](docs/architecture.md).

## Things that are intentionally out of scope

- Multi-user support
- A web UI beyond a single static page for paste-and-review
- LinkedIn scraping (paste the JD; do not automate scraping)
- Real-time streaming of generation (job is async, poll for completion)
- Multiple resume templates (one template, refined over time)
- A/B testing variants of resumes (pick one, ship it)
- Anything that requires the user to be on a desktop to use it

If a request would require any of the above, push back before implementing.
