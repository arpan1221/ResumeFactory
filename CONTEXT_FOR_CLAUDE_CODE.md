# CONTEXT_FOR_CLAUDE_CODE.md

> Single entry point. If you're an AI agent being handed this repo to build out, read this first and then follow the trail to the files referenced below.

## You are building

A personal resume / cover letter / application-question generation service for one user (Arpan Nookala). The scaffolding is in place. Your job is to take the scaffolding and ship a working v1 by following the build plan.

## Read this exact sequence first

1. [`CLAUDE.md`](CLAUDE.md) — non-negotiable project invariants
2. [`docs/user-profile.md`](docs/user-profile.md) — who this is for, including the prohibited-claim list (memorize this)
3. [`docs/architecture.md`](docs/architecture.md) — pipeline shape and data model
4. [`docs/product-spec.md`](docs/product-spec.md) — what the system does, in detail
5. [`docs/build-plan.md`](docs/build-plan.md) — what to build, in what order
6. [`docs/decisions.md`](docs/decisions.md) — why the choices are what they are. Do not relitigate without strong cause.
7. [`docs/runbook.md`](docs/runbook.md) — operations
8. [`app/CLAUDE.md`](app/CLAUDE.md) — rules for code in `app/`
9. [`corpus/CLAUDE.md`](corpus/CLAUDE.md) — corpus schema

## Mental model in one paragraph

A FastAPI service accepts a JD, classifies it into one of 7 archetypes, retrieves the best matching past resume as a scaffold + relevant experience bullets from a curated corpus (LanceDB), generates a tailored LaTeX resume via Sonnet 4.7, fact-checks every claim against the corpus (hard fail on a prohibited-claim list, soft fail on unsupported claims), scores it against an ATS rubric, runs at most one refinement pass if it falls short, compiles to a one-page PDF, generates a matching cover letter, optionally answers application questions, then writes the artifacts back to the corpus repo so future runs can scaffold from this one. Hosted on Render. Triggered from an iOS Shortcut. One person, one corpus, hard authenticity gate, fast.

## What is already in place

- Full directory layout
- All inter-stage Pydantic schemas (`app/schemas.py`)
- Settings module (`app/config.py`), error taxonomy (`app/errors.py`)
- FastAPI app + routes + in-memory job store
- Orchestrator wiring all 10 stages (`app/generation/orchestrator.py`)
- Stubs for every agent: classifier, resume_generator, fact_checker, scorer, cover_letter, application_questions
- Shared Anthropic client with prompt caching support + retries (`app/agents/_client.py`)
- Prompt loader that parses `<!-- cache-block-start/end -->` markers (`app/agents/_prompt_loader.py`)
- Retrieval module: LanceDB store, Voyage embeddings, retriever, chunking (`app/retrieval/`)
- LaTeX compile module (`app/latex/compile.py`)
- Storage: persist, index_writer (write-back to LanceDB), git_writer (commit to corpus repo)
- All prompts written as markdown with cache markers (`app/prompts/*.md`)
- Corpus seeded with realistic content: experience vault (Parcyl, Cloud2 Labs, RUCI, DKSH/Google, projects, education, publications, skills), all 7 archetype playbooks, templates
- Reindex script (`scripts/reindex.py`) + sample payload
- Skeleton tests for API, schemas, prompt loader, chunking
- Dockerfile, Makefile, render.yaml, CI workflow, .env.example

## What's left to do, in order

See [`docs/build-plan.md`](docs/build-plan.md) for the full phased plan. The short version:

1. **Verify the corpus**: edit `corpus/experience-vault/*.md` to reflect Arpan's actual approved phrasings. Replace `corpus/templates/resume.tex.j2` with Arpan's actual production LaTeX template.
2. **Run `make index`** to populate LanceDB from the corpus. Confirm `make dev && curl /metadata` shows real chunk counts.
3. **Phase 3 onward**: implement / harden the LLM-calling stages one at a time. The scaffolding lets you mock LLM calls in tests while developing.
4. **Phase 5**: install TeX Live locally, get `pdflatex` compiling the template with a fixture body.
5. **End-to-end smoke test**: post `scripts/sample_payload.json` to `/generate`, poll for completion, inspect the output.
6. **Deploy to Render** following `docs/runbook.md`.
7. **Wire up iOS Shortcut**.

## Things to be careful about

### Authenticity
The prohibited-claim list in `docs/user-profile.md` is not a suggestion. It is a hard contract. The fact-checker enforces it and the run aborts on a hit. Memorize the list before generating prompts or test fixtures. The most common past mistakes:
- Claiming Azure / Microsoft ecosystem
- Claiming AWS for the Google/DKSH role (it's GCP only)
- Claiming Python/FastAPI as the Parcyl backend (it's NestJS/TypeScript)
- Claiming LLM work at the RUCI Lab (it's traditional statistical ML only)
- Implying Arpan built or led a team at Parcyl (he's the first engineering hire; team is small)

### Voice
- No em dashes anywhere
- Cover letter sign-off is exactly "Warm regards"
- Preferred verbs: Architected, Orchestrated, Instrumented, Constructed, Enforced, Deployed
- Avoid "Built" and "Developed"

### Formatting
- Resume is always exactly one page
- Education is never trimmed
- Trim order: Publications → Projects → Experience

### Cost
- Use prompt caching aggressively (system prompts + template + scaffold are cached)
- One refinement pass max
- Sonnet 4.7 for generation, Haiku 4.5 for classification

### What NOT to do
- Do not introduce new dependencies without justifying in `docs/decisions.md`
- Do not call the Anthropic API outside `app/agents/_client.py`
- Do not write to the corpus during generation (write-back is its own stage)
- Do not add multi-user / auth scaffolding — this is a personal tool
- Do not add multiple resume templates — one template, refined
- Do not add a fancy observability stack until you've shipped v1

## Where to look when stuck

- "What should this agent return?" → `app/schemas.py`
- "What's the contract between this stage and the next?" → `app/generation/orchestrator.py`
- "How should the prompt look?" → `app/prompts/<stage>.md`
- "How does LanceDB persist this?" → `app/retrieval/store.py`
- "Is this claim allowed?" → `docs/user-profile.md` § Authenticity rules + the per-role `do-not-claim` sections in `corpus/experience-vault/*.md`
- "Which archetype gets this JD?" → `corpus/archetypes/README.md` and the playbook files

## Definition of done for v1

- `make dev` runs.
- `curl /generate` with `scripts/sample_payload.json` returns a job_id.
- After ~60-90s, `curl /jobs/{id}` returns artifacts with a non-null `resume_pdf` URL.
- The resume PDF is exactly one page.
- The ATS score is ≥ 85.
- The fact-checker passes (no prohibited claims, no unsupported claims).
- The cover letter ends with "Warm regards".
- The application question answers (if any) are consistent with the resume.
- The whole thing deployed to Render and triggerable from an iOS Shortcut.

That's v1. Everything else in `docs/build-plan.md` Phase 11 is v2.
