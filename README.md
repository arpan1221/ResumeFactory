# Resume Factory

A personal service that turns a job description into a tailored, one-page LaTeX resume, cover letter, and application-question answers, in seconds. Built for one person (Arpan Nookala), grounded in a curated corpus of real experience, with hard authenticity gates.

## Why

Ten months of manually tailoring resumes through a Claude project workflow proved the pattern works. This codifies it: same retrieval logic, same scoring rubric, same voice rules, but automated, available from a phone, and fast.

## What you get per run

For each `POST /generate` call:

- **`resume.pdf` + `resume.tex`** — single-page, tailored to the JD, scored ≥ 80 against an ATS rubric, fact-checked against the corpus
- **`cover_letter.pdf` + `cover_letter.tex`** — in voice, sign-off "Warm regards", no em dashes
- **`answers.json`** — answers to any application questions you passed in, each with character count
- **A git commit** to the corpus with every artifact + the input JD + the score and flags, so the next run can learn from this one

## Quick start

```bash
git clone <repo>
cd resume-factory
cp .env.example .env  # fill in ANTHROPIC_API_KEY, VOYAGE_API_KEY
uv sync
make index            # builds LanceDB from corpus/
make dev              # runs at http://localhost:8000
```

Then:

```bash
curl -X POST http://localhost:8000/generate \
  -H "Authorization: Bearer $RESUME_FACTORY_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "job_description": "...",
    "questions": ["Why are you a good fit for this role?"]
  }'
```

## Stack

| Layer | Choice |
|---|---|
| Backend | FastAPI on Render |
| LLM | Anthropic API (Sonnet 4.6 for generation, Haiku 4.5 for classification) |
| Embeddings | Voyage AI (`voyage-3`) |
| Vector store | LanceDB (embedded, on Render persistent disk) |
| LaTeX | TeX Live in the Docker image, `pdflatex -interaction=nonstopmode` |
| Corpus | Markdown files in a git repo (this repo or a separate private one) |
| Trigger | iOS Shortcut → HTTPS POST → push notification with PDF links |

## Read next

- [`CLAUDE.md`](CLAUDE.md) — invariants and project rules
- [`docs/architecture.md`](docs/architecture.md) — how the pipeline is structured
- [`docs/product-spec.md`](docs/product-spec.md) — what the product does, in detail
- [`docs/user-profile.md`](docs/user-profile.md) — who this is for and what they care about
- [`docs/runbook.md`](docs/runbook.md) — deployment and operations
- [`docs/decisions.md`](docs/decisions.md) — architectural decisions log

## Status

Scaffolding only. See [`docs/build-plan.md`](docs/build-plan.md) for the order to implement modules.
