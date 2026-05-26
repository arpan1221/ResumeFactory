# Build Plan

> Implement in this order. Each phase produces something testable.

## Phase 0 — Corpus seeding (before any code)

The system is useless without a corpus. This phase is manual content work, not coding.

- [ ] Populate `corpus/experience-vault/` with one markdown file per role:
  - `parcyl.md`
  - `cloud2-labs.md`
  - `ruci-lab.md`
  - `dksh-google.md`
  - Plus `projects.md`, `education.md`, `publications.md`
- [ ] Each file follows the schema in `corpus/CLAUDE.md` (frontmatter + bullets with metadata).
- [ ] Populate `corpus/archetypes/` with one `playbook.md` per archetype listed in `docs/user-profile.md`.
- [ ] Drop the current LaTeX template into `corpus/templates/resume.tex.j2`.
- [ ] Drop 5–10 of the best past resumes into `corpus/past-resumes/`, each with a `metadata.yaml` sidecar (target role, archetype, company, date).
- [ ] Drop 3–5 best past cover letters into `corpus/past-cover-letters/`.

**Done when:** the corpus directory has real content, not stubs. The code that follows assumes content exists.

## Phase 1 — Skeleton (no LLM yet)

Goal: HTTP request comes in, returns a fake but well-formed response. No real generation.

- [ ] `app/main.py`: FastAPI app with `/healthz`, `/generate`, `/jobs/{id}`.
- [ ] `app/config.py`: load env vars, expose a `Settings` Pydantic model.
- [ ] `app/schemas.py`: all the dataclasses from `docs/architecture.md`.
- [ ] `app/api/routes.py`: thin handlers that validate input, enqueue a job, return job_id.
- [ ] `app/api/jobs.py`: in-memory job tracker (no Redis, no database — a dict is fine for v1).
- [ ] `app/generation/orchestrator.py`: stubs that return canned data for each stage.
- [ ] `Dockerfile`, `Makefile`, `.env.example`, `pyproject.toml`.
- [ ] `tests/test_api_skeleton.py`: hit `/generate` with a fake JD, get a job_id back, poll `/jobs/{id}`, get a "complete" status with stub PDF paths.

**Done when:** `make dev` runs and the skeleton test passes.

## Phase 2 — Retrieval

Goal: real content comes back when you query.

- [ ] `app/retrieval/chunking.py`: chunk markdown files into `CorpusChunk` objects. Strategy: one chunk per bullet for experience vault, one chunk per section for archetype playbooks, full files for past resumes.
- [ ] `app/retrieval/embeddings.py`: Voyage AI client. Batched calls, retries, cost logging.
- [ ] `app/retrieval/store.py`: LanceDB wrapper with three tables (`experience_chunks`, `past_resumes`, `past_answers`). CRUD + hybrid search.
- [ ] `app/retrieval/retriever.py`: orchestrates a `RetrievalBundle` from JD + archetype + keywords.
- [ ] `scripts/reindex.py`: walks `corpus/`, embeds everything, populates LanceDB.
- [ ] `make index` target.
- [ ] `tests/test_retrieval.py`: index a small fixture corpus, query for "founding engineer," assert the right scaffold and chunks come back.

**Done when:** `make index && curl /metadata` returns nonzero chunk counts and a query through retriever returns sensible results manually.

## Phase 3 — Classifier

Goal: archetype routing works.

- [ ] `app/agents/_client.py`: shared Anthropic client with prompt caching, retry, cost tracking.
- [ ] `app/prompts/classifier.md`: the prompt (markdown, with cached blocks marked).
- [ ] `app/agents/classifier.py`: Haiku call returning `ClassifierOutput`.
- [ ] `tests/test_classifier.py`: 6 sample JDs, one per archetype, assert correct classification.

**Done when:** classifier hits ≥ 5/6 on the test fixture.

## Phase 4 — Resume generator + fact checker

Goal: a real resume gets generated and fact-checked.

- [ ] `app/prompts/resume_generator.md`: the system prompt. Includes the prohibited-claim list verbatim, the LaTeX template rules, the action-verb preferences.
- [ ] `app/agents/resume_generator.py`: Sonnet call returning `GeneratedResume` (tex + ClaimMap).
- [ ] `app/prompts/fact_checker.md`: the system prompt. Includes the prohibited list as hard-fail conditions.
- [ ] `app/agents/fact_checker.py`: Sonnet call returning `FactCheckReport`.
- [ ] `tests/test_generator_fact_check.py`:
  - Generate from a real JD, assert tex compiles, assert claim map is non-empty.
  - Inject a forbidden claim into a generated resume and assert the fact-checker catches it.

**Done when:** real resumes generate end-to-end, fact-checker catches at least the prohibited-list violations on synthetic injections.

## Phase 5 — LaTeX compile

Goal: `.tex` becomes `.pdf` reliably, one page.

- [ ] `app/latex/compile.py`: subprocess wrapper for `pdflatex -interaction=nonstopmode`, runs twice, captures log.
- [ ] `app/latex/page_check.py`: `pdfinfo`-based page count check.
- [ ] `Dockerfile` updated to install TeX Live (minimal set: `texlive-latex-base`, `texlive-latex-recommended`, `texlive-fonts-recommended`, `texlive-xetex` if needed).
- [ ] `tests/test_compile.py`: take a known-good `.tex`, compile, assert PDF exists, page count = 1.

**Done when:** end-to-end compile works in the dockerized environment.

## Phase 6 — Scorer + refinement loop

Goal: quality gate is enforced.

- [ ] `app/prompts/scorer.md`: rubric with explicit point allocations.
- [ ] `app/agents/scorer.py`: Sonnet call returning `ATSReport`.
- [ ] Orchestrator updated to run scorer + conditional refinement (max 1 pass).
- [ ] `tests/test_scorer.py`: known-good resume → score ≥ 85. Known-bad (vague bullets) → score < 70.

**Done when:** full pipeline runs with quality gate, and the gate actually triggers refinement on bad output.

## Phase 7 — Cover letter

- [ ] `app/prompts/cover_letter.md`: voice rules, "Warm regards", no em dashes.
- [ ] `app/agents/cover_letter.py`.
- [ ] `corpus/templates/cover_letter.tex.j2`.
- [ ] `tests/test_cover_letter.py`: generated cover letter contains "Warm regards," no em dashes, references the role and company from the JD.

## Phase 8 — Application questions

- [ ] `app/prompts/question_classifier.md` (behavioral/fit/technical/other).
- [ ] `app/prompts/question_answer.md` (templates per shape).
- [ ] `app/agents/application_questions.py`.
- [ ] `tests/test_questions.py`.

## Phase 9 — Storage and write-back

- [ ] `app/storage/persist.py`: save artifacts to disk at `outputs/{job_id}/`.
- [ ] `app/storage/index_writer.py`: embed the new resume's chunks into LanceDB.
- [ ] `app/storage/git_writer.py`: commit artifacts + JD to the corpus repo.
- [ ] `app/api/routes.py`: signed-URL endpoints for downloading artifacts.

## Phase 10 — Deployment

- [ ] Render service config (`render.yaml`).
- [ ] Persistent disk mounted at `/data` for LanceDB and outputs.
- [ ] GitHub Actions: lint, type-check, test on PR; deploy on main.
- [ ] `docs/runbook.md` updated with the real deploy steps.

## Phase 11 — Triggers and feedback loop

- [ ] iOS Shortcut: documented in `docs/shortcuts.md` with the exact JSON body and how to POST.
- [ ] `PATCH /jobs/{job_id}/final`: upload edited `.tex`, diff against generated, store the diff as preferred phrasing.
- [ ] `app/retrieval/preferred_phrasings.py`: a fourth LanceDB table, queried during generation as soft bias.

## Phase 12 — Queue + batching backbone (ADR-008, server-only)

Goal: `POST /queue` accepts JDs, flushes via Anthropic Batches API, fans results through existing pipeline. No extension yet — test with curl.

- [ ] `app/queue/schema.sql`: SQLite tables — `queue_jobs(id, status, url, page_html, extracted_fields_json, notes, priority, batch_id, attempt, created_at, updated_at)`, `batches(id, anthropic_batch_id, status, submitted_at, completed_at, job_count)`.
- [ ] `app/queue/store.py`: async SQLite wrapper (`aiosqlite`). CRUD + `(canonical_url, role_title)` dedupe lookup.
- [ ] `app/queue/parser.py`: server-side JD parser. Takes `page_html`, returns `{company, role_title, location, jd_text}`. Uses `selectolax` or `readability-lxml` (cheap); falls back to a Haiku call only when heuristics fail.
- [ ] `app/queue/worker.py`: asyncio task started on app startup. Loop: check pending count and oldest-pending-age every 30s; flush when N≥8 or T≥20min. Flush = build batch request from pending jobs, call `client.beta.messages.batches.create`, store `batch_id`, mark jobs `batched`.
- [ ] `app/queue/poller.py`: separate asyncio task. Every 2 min: for each `batches` row with status `in_progress`, poll Anthropic; on `ended`, retrieve results and call `orchestrator.run_pipeline_from_batch_result(job, draft)` for each. Failed jobs: re-batch once (`attempt=2`), then synchronous fallback with `quality: degraded`.
- [ ] `app/agents/_client.py`: add a `batch_resume_request(job_input)` that returns the `Request` payload (params, messages, cache breakpoints) without sending. Worker collects N of these.
- [ ] `app/api/queue_routes.py`: `POST /queue` (accepts `{url, page_html, extracted_fields?, notes?, priority?}` → 202 with `job_id, batch_eta`), `GET /queue` (list pending + recent), `GET /queue/{job_id}` (single job status). Reuses `require_api_key`.
- [ ] Wire worker + poller startup in `app/main.py` lifespan handler.
- [ ] Tests: `tests/test_queue_dedup.py`, `tests/test_queue_flush.py` (mock Anthropic batch API), `tests/test_queue_partial_failure.py`.
- [ ] Per-batch cost report written to `corpus/past-resumes/<job>/cost.json`.

**Done when:** `curl -X POST /queue` 8 times → worker flushes a real batch → all 8 resumes land in `corpus/past-resumes/` with cost report under $0.15 each.

## Phase 13 — Faithfulness gate

Goal: every bullet in every generated artifact traces to a corpus chunk; failing bullets are stripped before write-back.

- [ ] `app/agents/faithfulness.py`:
  - `tier1_check(bullet, supporting_chunks)`: lexical token overlap + embedding cosine threshold (cheap, runs on every bullet).
  - `tier2_check(bullet, supporting_chunks)`: Haiku entailment call. Batched alongside main generation request.
  - `gate(resume_draft, retrievals)`: returns `(passing_bullets, stripped_bullets, attempt_regen)`.
- [ ] `app/prompts/faithfulness.md`: prompt for tier-2 entailment.
- [ ] Wire into orchestrator after resume generation, before LaTeX compile. One regen attempt for stripped bullets; second failure → `quality: degraded`.
- [ ] Extend `JobResult` schema with `faithfulness: {bullets_checked, bullets_stripped, tier2_calls}`.
- [ ] Tests: `tests/test_faithfulness_known_bad.py` (fixture with deliberate hallucinations from invariants §2), `tests/test_faithfulness_known_good.py`.

**Done when:** running the test fixtures, every prohibited claim (Azure at Parcyl, Qdrant at Parcyl, etc.) is caught and stripped.

## Phase 14 — Workspace UI

Goal: `/jobs/{id}` shows resume + cover letter + question generator + outreach tab. Server-rendered, no React.

- [ ] `app/api/workspace.py`: routes for `GET /jobs/{id}` (detail page), `GET /jobs` (list page), `POST /jobs/{id}/questions` (run question agent on user-pasted questions), `POST /jobs/{id}/regenerate` (priority lane).
- [ ] `app/templates/`: Jinja2 templates — `base.html`, `job_detail.html` (three tabs: resume, questions, outreach), `job_list.html`.
- [ ] Frontend: HTMX for tab swapping + form posts. Alpine for inline edits. No build pipeline.
- [ ] PDF preview via `<embed>` pointing at `GET /jobs/{id}/resume.pdf`.
- [ ] Retrieval debug sidebar: `GET /jobs/{id}/retrievals` returns the chunks used, rendered as collapsible cards.
- [ ] Acceptance of edited Q&A answers writes to `corpus/past-answers/<job>/<question_slug>.md`.
- [ ] Tests: `tests/test_workspace_routes.py` (happy path + 404 on bad job_id).

**Done when:** open `/jobs/{some_job_id}` in a browser, see PDF, paste two questions, get answers back without leaving the page.

## Phase 15 — Browser extension

Goal: side panel on any JD page; one click queues; same panel shows the inbox.

- [ ] New repo or top-level `extension/` directory (recommend sibling repo `resume-factory-extension/` for clean separation).
- [ ] `manifest.json` (MV3): `sidePanel`, `storage`, `contextMenus`, host permissions for LinkedIn / Greenhouse / Lever + `<all_urls>` for the generic fallback.
- [ ] `src/content/extract.ts`: site-specific extractors (`linkedin.ts`, `greenhouse.ts`, `lever.ts`, `generic.ts` using Readability). Returns `{company, role_title, location, jd_text, page_html, detected_questions?}`.
- [ ] `src/content/extract.greenhouse.ts` + `lever.ts`: also pull application questions from the form DOM (selector-based).
- [ ] `src/sidepanel/`: Preact app (tiny, no React build heft). Two views: **Submit** (current page extraction + Queue button) and **Inbox** (list of jobs from `GET /queue`).
- [ ] `src/background/queue.ts`: handle Queue button click, POST to server, retry on failure via `chrome.storage.local` stash.
- [ ] `src/options/`: API key + server URL settings.
- [ ] Context menu: "Send selection to Resume Factory" as fallback.
- [ ] Inbox row click → `chrome.tabs.create({url: serverURL + '/jobs/' + id})`.
- [ ] Polling: side panel calls `GET /queue?since=<lastSeen>` every 60s when open, updates badge count.
- [ ] Tests: vitest for extractors against saved HTML fixtures.

**Done when:** install unpacked extension, browse to a LinkedIn JD, click Queue, see it appear in inbox, get notified when ready.

## Phase 16 — Outreach agent

Goal: workspace Outreach tab generates grounded DMs given a structured target form + optional pasted profile text.

- [ ] `app/agents/outreach.py`: generation function. Takes `{target, goal, tone_preset, pasted_profile?, job_id}`, retrieves shared-context hooks, generates 2–3 variants ≤300 chars.
- [ ] `app/retrieval/outreach.py`: retrieval slice — query corpus for entries that overlap with `pasted_profile + target.company + target.title`. Different from resume retrieval (which queries against JD).
- [ ] `app/prompts/outreach_*.md`: three preset prompts (`peer_direct`, `respectful_junior_to_senior`, `warm_alum`).
- [ ] Outreach-specific faithfulness gate: every reference to the target's experience must appear verbatim in `pasted_profile`. Implement as a post-generation regex/substring check, not an LLM call (cheaper and more reliable for verbatim).
- [ ] Workspace Outreach tab: structured form (name, title, company, target_type, goal, tone_preset) + paste textarea + "Generate" button. Output: 3 variants with "copy" buttons. "Save" persists to `corpus/past-outreach/<job_id>/<target_slug>.md`.
- [ ] Tests: `tests/test_outreach_groundedness.py` — verify invented claims are caught and that no-overlap targets get honest cold opens, not faked rapport.

**Done when:** generate outreach for a real target, every factual reference traces to either corpus or pasted text.

## Phase 17 — Notifications (email digest)

Goal: one email per batch flush with download links.

- [ ] `app/notifications/email.py`: SMTP client (Render-friendly: SendGrid or Resend free tier).
- [ ] Trigger: poller's batch-completion handler enqueues an email after all jobs in the batch finish pipeline.
- [ ] Template: one email listing all jobs in the batch with company/role/ATS score/quality flag/workspace link.
- [ ] Settings: `SMTP_*` env vars, `NOTIFY_EMAIL` recipient.
- [ ] Failure: log and continue; never fail a job because email failed.

**Done when:** batch flushes → email arrives with N rows → each link opens the workspace detail page.

## Implementation order and dependencies

```
Phase 12 (queue) ──┬─→ Phase 13 (faithfulness) ──┐
                   │                              ├─→ Phase 14 (workspace) ──→ Phase 16 (outreach)
                   └─→ Phase 17 (notifications) ──┘                                     │
                                                                                        │
                                       Phase 15 (extension) ────────────────────────────┘
```

Phases 12, 13, 17 are server-only and can ship without any UI. Phase 14 is the first thing the user sees. Phase 15 (extension) and Phase 16 (outreach) depend on Phase 14's workspace existing but are independent of each other after that.

**Suggested merge order:** 12 → 13 → 17 → 14 → 15 → 16. Reason: get the cost-saving batching live first (12+13) so even curl-driven usage benefits; notifications (17) closes the loop without needing a UI; workspace (14) unlocks visual review; extension (15) is the friction reducer; outreach (16) is the last new agent.

## What's deferred to v3

- A web UI beyond the workspace (e.g., a public marketing page)
- Multiple resume variants per JD
- LangSmith / Langfuse observability hookup (use the built-in logs first; add tracing only if it pulls its weight)
- Anything that involves a second human user
- LinkedIn profile scraping (paste-only, per ADR-008 outreach rules)
- Auto-discovery of JDs (e.g., scraping LinkedIn search results)
