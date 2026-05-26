# Architecture Decisions

> Append-only log of significant choices and the reasoning. New decisions go at the top.

## ADR-008: Browser extension + batched queue + workspace UI

**Date:** 2026-05-25
**Status:** Accepted

### Context
The current `POST /generate` endpoint is synchronous-ish (returns 202, polled via `/jobs/{job_id}`) and assumes one-at-a-time, human-in-the-loop usage. The user wants a different mode: while browsing, click "send to Resume Factory" on any JD, batch it with other queued JDs into a cost-optimized run, then later open a workspace view to review the generated resume, draft application-question answers, and compose outreach DMs to specific people at the company.

**Target unit economics:** 20 resumes, each >80 ATS score, zero unsupported claims, for ≤ $3 total (~$0.15/resume, ideally lower). Today a one-off run with full corpus context and an Opus refinement pass lands closer to $0.40–$0.80/resume depending on JD length and refinement, so the target requires real architectural change, not just prompt tightening.

### Decision
Three surfaces on top of the existing pipeline:

#### 1. Browser extension (Chrome MV3, Firefox-compatible manifest)
- **Side panel** (Chrome `sidePanel` API, not popup — stays open while reading).
- Content script detects JD pages via a site-pattern allowlist (LinkedIn `/jobs/view/`, Greenhouse, Lever, etc.) plus a Readability-based generic fallback (triggers on pages with >300 words of job-like text).
- Card shows extracted **company / role title / location** (client-side heuristics, user can edit inline), JD preview, optional **notes** textarea, primary button **Queue for resume**. Context-menu fallback ("Send selection to Resume Factory") covers pages where extraction fails.
- Side panel also serves as the **inbox**: list of all jobs with status badge (`queued` / `batched` / `ready` / `degraded` / `failed`), ATS score, queued-at. Filters by status/company/time. Clicking a row opens the detail workspace in a new tab.
- Auth via a single user API key stored in extension settings (matches the "no multi-tenancy" invariant).

#### 2. Batching queue worker (`/queue` endpoint)
- Jobs land in SQLite (`queue.db` on the Render persistent disk — same disk as LanceDB) with a `(canonical_url, role_title)` hash for duplicate detection.
- Worker (asyncio task in the FastAPI process) flushes when **N=8 pending jobs accumulate OR T=20 min** since oldest pending — small enough that cache amortization works, large enough to avoid waiting hours on slow days.
- Flushing submits all pending jobs as a single Anthropic **Message Batches API** request, stores `batch_id`, transitions jobs `pending → batched`. Poller checks status every 2 min; on completion, each job fans out through the rest of the pipeline (faithfulness, ATS score, refinement, LaTeX compile, write-back) in parallel.
- A `priority=now` flag on `/queue` bypasses batching entirely — these jobs go through the existing `/generate` path and never touch the queue table, so they can't race with batch submission.

#### 3. Workspace UI (`/jobs/{id}` route, served by FastAPI)
Per-job detail page with three tabs:
- **Resume + cover letter** — PDF preview, view `.tex` source, regenerate (priority lane, not batched).
- **Application questions** — paste questions (one per line) or auto-extract from JD when the source page exposes them (Greenhouse/Lever ATS pages do, LinkedIn doesn't). Existing `application_questions` agent generates grounded answers; edits persist; "accept" writes to `corpus/past-answers/<job>/`.
- **Outreach** — new agent (see below).

Sidebar shows retrieval debug: which corpus chunks supported this job, expandable for sanity-checking grounding.

#### Outreach agent (new)
- Input: structured form (target name, title, company, target type [`recruiter` / `hiring_manager` / `peer` / `alum` / `cold`], goal [`referral` / `informational` / `follow_up` / `re_engagement`], tone preset [`peer-direct` / `respectful-junior-to-senior` / `warm-alum`]) **plus** an optional "paste anything you know about them" textarea (LinkedIn About, recent posts, etc.). No scraping — paste-only, stays on the right side of TOS.
- Output: 2–3 message variants ≤ 300 chars (LinkedIn non-connection DM cap), with an "expand to long-form" toggle for the 8000-char connection case.
- Retrieval: different slice from resume retrieval. Pulls **shared-context hooks** — corpus entries that overlap with the target's pasted profile (same school, prior company, technology, project domain). If no overlap is found, agent produces an honest cold open rather than fake rapport.
- **Stricter faithfulness gate than resumes** — outreach hallucinations are socially catastrophic:
  - Hard ban on invented mutual context. References to the target's experience require the phrase to appear verbatim in the pasted profile text.
  - No invented compliments ("I loved your talk on X" requires X to be in pasted text).
  - Tone is preset-driven, not free-form, to prevent voice drift.
- Write-back to `corpus/past-outreach/<job_id>/<target_slug>.md`.

### Cost model (target)
Per resume, with caching + batching:

| Component | Tokens | Rate | Cost |
|---|---|---|---|
| Cached system + corpus + template (read) | ~15k | $0.30/Mtok (Sonnet cache read, batched) | $0.0045 |
| Retrieved chunks + JD (fresh input, batched) | ~4k | $1.50/Mtok (Sonnet input, batched 50% off) | $0.006 |
| Resume draft output (batched) | ~2k | $7.50/Mtok (Sonnet output, batched 50% off) | $0.015 |
| Fact-check pass (Haiku, batched) | ~6k in / 1k out | Haiku batched | ~$0.005 |
| ATS scorer + cover letter + Q&A (amortized) | ~5k out | mixed | ~$0.03 |
| Embeddings (Voyage, JD only) | ~1k | $0.06/Mtok | negligible |
| **Per-resume total** | | | **~$0.06–$0.10** |

At $0.10/resume, 20 resumes = $2.00, leaving headroom under the $3 target. The dominant variable is output tokens — keeping cover letters and Q&A answers tight is what makes the budget work.

### Faithfulness / grounding gate
The existing fact-checker (ADR invariants §1) becomes a hard precondition for write-back. Per-bullet entailment check against the retrieved chunks that supported it:

- **Tier 1 (cheap):** lexical + embedding cosine between bullet and supporting chunk(s). Fast, runs on every bullet, flags only obvious drift.
- **Tier 2 (LLM):** Haiku entailment call (`Does chunk X support claim Y? yes/no/partial`) on bullets that fail Tier 1 or contain numeric claims. Batched alongside the main generation in the same Batches submission so it adds latency-zero, only token cost.
- **Hard fail:** any bullet that Tier 2 says "no" → bullet is stripped and regenerated once. If second attempt also fails → resume is marked `quality: degraded` (per ADR-003, no further loops).

This is stricter than the current fact-checker, which is a final review pass. The point is to move grounding into the same batch so it doesn't add a synchronous round-trip.

### Reasoning
- **Batches API is the right primitive.** 50% discount, 24h SLA. The user's mental model ("queue up JDs, get resumes later") already tolerates batch latency. Synchronous is preserved via the `priority=now` lane.
- **Prompt caching is the other half of the math.** The corpus chunks + system prompt + template are identical across every job in a batch. Caching them once per batch (or once per 5-min window for the priority lane) is what drops the cached-read line in the table above to nearly zero.
- **Extension keeps the friction model right.** The user already browses jobs; adding a single click is materially better than copy/paste into a web form. MV3 + a content script is ~150 lines.
- **SQLite for the queue.** No new service. Already have a persistent disk. Postgres would be overkill; Redis would be a new dependency.

### Rejected / deferred alternatives
- **Streaming generation in the extension popup.** Tempting UX, but breaks the batching cost model and the project's "no real-time streaming" non-goal.
- **A separate worker process / Celery.** SQLite + a single asyncio worker task in the FastAPI process is enough at this volume (≤ a few hundred jobs/month). Adding a queue broker is premature.
- **Per-job Haiku-only generation to cut cost further.** Tested informally before; Haiku doesn't hit the bullet-quality bar consistently. Sonnet for generation, Haiku for verification is the sweet spot.
- **Re-ranking retrieved chunks with a cross-encoder.** Would improve grounding precision but adds another model dependency. Defer until we see actual faithfulness failures on Tier 2.

### End-to-end flow (and failure modes at each hop)

1. **JD page → side panel detection.** Allowlist + Readability fallback. *Failure:* extraction empty → button disabled, context-menu "Send selection" path available.
2. **Queue submit.** Background worker POSTs `{url, page_html, extracted_fields, notes}` to `/queue`. Sends raw HTML so server can re-parse — single source of parsing truth. *Failure (network/auth):* stash in `chrome.storage.local`, retry on browser idle, yellow badge until exhausted. *Failure (duplicate):* server returns existing `job_id`, panel says "Already queued Xh ago."
3. **Queue → batch flush.** N=8 / T=20min trigger. *Failure (Anthropic batch submit):* exponential backoff (1m, 5m, 25m); after 3 attempts mark `stuck`, surface in panel for manual retry.
4. **Batch poll → fan-out.** *Failure (partial batch):* successful jobs proceed; failed jobs re-enter `pending` with `attempt=2`; on second failure ship `quality: degraded` with whatever output we have.
5. **Faithfulness gate.** Bullet stripped + regenerated once; second failure → `quality: degraded` (per ADR-003).
6. **LaTeX compile.** Existing overflow-trim fallback. *Failure (still won't compile):* save `.tex` source, notify with raw markdown resume as backup.
7. **Notification.** Extension badge update + email digest after each batch flush (both — badge for browser-open case, email for browser-closed).

### Resolved design choices
- **Priority lane isolation:** priority jobs go through existing `/generate`, never touch the queue table. No locking needed.
- **Partial-batch failures:** re-batch once, then synchronous fallback with `quality: degraded` flag if still failing.
- **JD parsing:** server-side. Extension sends raw HTML + heuristic fields; server is authoritative.
- **Notifications:** extension badge + email digest, both.
- **Target info for outreach:** structured form + optional paste textarea (paste-only, no LinkedIn scraping).

### Consequences
- New modules:
  - `app/queue/` — SQLite schema, worker loop, batch submission, poller.
  - `app/agents/faithfulness.py` — Tier 1 (lexical/cosine) + Tier 2 (Haiku entailment).
  - `app/agents/outreach.py` — outreach generation with stricter grounding rules.
  - `app/api/workspace.py` — `/jobs/{id}` page routes, tab handlers.
- New endpoints: `POST /queue`, `GET /queue`, `GET /jobs/{id}`, `POST /jobs/{id}/questions`, `POST /jobs/{id}/outreach`.
- New corpus subdir: `corpus/past-outreach/<job_id>/<target_slug>.md`.
- New repo (or subdir): `extension/` — MV3 manifest, content script, side panel SPA, options page. Sibling repo keeps extension build tooling separate from Python service; revisit if cross-repo coordination becomes painful.
- Cost observability: per-batch cost report at `corpus/past-resumes/<job>/cost.json` to verify the $0.10/resume target.
- Batches API's 24h SLA is the user-visible promise (in practice usually minutes).
- The workspace UI introduces a real frontend surface for the first time. Keep it minimal — HTMX or Alpine over a tiny Jinja template, no React build pipeline unless the outreach tab grows enough to need it.

---

## ADR-007: Defer Agent SDK / Managed Agents adoption

**Date:** 2026-05-24
**Status:** Accepted

### Context
Anthropic offers a Claude Agent SDK and a Managed Agents hosted runtime. Both are real and capable. The question is whether to build this pipeline on top of one of them.

### Decision
Use the direct Anthropic Messages API. No Agent SDK, no Managed Agents.

### Reasoning
- This pipeline is linear, not exploratory. It has a deterministic stage sequence with a single bounded refinement loop. Agent SDK's value (tool loops, file I/O, MCP, parallelization) maps poorly to this shape.
- Direct API calls are cheaper per token (no infrastructure overhead).
- The June 15, 2026 billing change moves Agent SDK usage off the Max subscription onto a separate $200/month credit pool. The direct API bills against regular API credits regardless, so the user's existing API credit balance is what funds this service.
- Adding the SDK abstraction would add learning curve, lock-in to Anthropic's iteration speed on the SDK, and complexity that the use case doesn't need.

### Consequences
- We write our own orchestrator. ~200 lines of Python. Not a hardship.
- If we later want long-horizon agentic features (e.g., a real-time job-monitoring agent that watches LinkedIn and triggers runs), we may revisit and use the SDK for that surface only. That would be a new service, not a refactor of this one.

---

## ADR-006: LanceDB embedded over hosted vector DBs

**Date:** 2026-05-24
**Status:** Accepted

### Context
The corpus is small (low thousands of chunks). Several vector DB options exist: LanceDB embedded, DuckDB VSS, Postgres + pgvector, Qdrant Cloud, Pinecone, Supermemory.

### Decision
LanceDB embedded, stored on a Render persistent disk.

### Reasoning
- No separate service to operate or pay for.
- The user has shipped LanceDB before (Foldex, paper recommender), so productivity is immediate.
- For low-thousand chunk corpora, embedded is faster end-to-end than hosted (no network hop).
- Persistent disk gives durability without a database.

### Rejected alternatives
- **DuckDB VSS**: equally valid. LanceDB chosen because its vector-first design is better-tested.
- **Postgres + pgvector**: works but adds a service to manage. Overkill for this volume.
- **Qdrant Cloud / Pinecone**: cost and lock-in without commensurate benefit at this scale.
- **Supermemory**: solves a different problem (extracting facts from conversation, contradiction resolution, user profiles). Our corpus is curated by hand and append-only by design. The memory-API abstraction doesn't match our data model. Building our own "preferred phrasings" learning loop teaches us more and stays within our control.

### Consequences
- Single-node only. If we ever needed horizontal scale, we'd migrate to pgvector. We won't.
- Reindex cost is small enough that we can rebuild from scratch on every container restart if we want to.

---

## ADR-005: Voyage AI for embeddings

**Date:** 2026-05-24
**Status:** Accepted

### Context
Anthropic does not ship a first-party embeddings model. Options: Voyage AI (Anthropic-recommended), OpenAI `text-embedding-3-small`, open-source models (BGE, etc.) self-hosted.

### Decision
Voyage AI, `voyage-3`.

### Reasoning
- Anthropic recommends Voyage; pairing aligns with the rest of the stack.
- `voyage-3` is high quality and cheap (~$0.06/M tokens).
- Hosted means no GPU to run; no maintenance.

### Consequences
- Adds a second API dependency (Voyage in addition to Anthropic).
- Embeddings cost is negligible relative to generation, so this doesn't change the cost model meaningfully.

---

## ADR-004: Prompts live as markdown files, not Python literals

**Date:** 2026-05-24
**Status:** Accepted

### Context
Prompts can live inline in agent code as triple-quoted strings, or as separate markdown files loaded at startup.

### Decision
Markdown files under `app/prompts/`. Loaded by agent modules.

### Reasoning
- Prompts are the highest-leverage artifact in this system. They need to be reviewable as text, diff-able in PRs, and editable without touching Python.
- Cached prompt blocks are explicit boundaries (`<!-- cache-block -->`) that the loader respects.
- Long prompts (resume generator system prompt is ~3000 tokens) are unreadable as Python literals.

### Consequences
- Loader code in `app/agents/_prompt_loader.py` parses cache markers and Jinja-style placeholders.
- Version-controlled prompt history becomes the same git history as the code.

---

## ADR-003: One refinement pass, hard cap

**Date:** 2026-05-24
**Status:** Accepted

### Context
The fact-checker and scorer can flag a generated resume as below quality. We could loop until quality is met, or cap the loop.

### Decision
One refinement pass maximum. If the second-pass output still fails the quality gate, return it with a `quality: degraded` flag rather than looping further.

### Reasoning
- Two passes catches the vast majority of fixable issues.
- A third or fourth pass typically does not improve things — if the corpus genuinely lacks support for a JD's requirements, no amount of regeneration will fix it. Surface that honestly.
- Unbounded loops are how API costs and latency budgets get blown.

### Consequences
- We need a clear `quality: degraded` signal in the API response so the user knows when to review more carefully.

---

## ADR-002: Hosting on Render

**Date:** 2026-05-24
**Status:** Accepted

### Context
Need a place to deploy. Options: Render, Fly.io, Railway, AWS/GCP from scratch, Vercel/Netlify (serverless only).

### Decision
Render web service with attached persistent disk.

### Reasoning
- Native persistent disk is simpler than Fly volumes for our case.
- Free tier exists; reasonable paid tier ($7/month for a small instance) when we want no cold starts.
- GitHub auto-deploy is built in.
- Render handles HTTPS, custom domains, and basic monitoring out of the box.

### Rejected alternatives
- **Vercel / Netlify**: serverless function timeouts (10–30s) don't fit a 60–90s pipeline. PDF compilation is also awkward in a serverless context.
- **Fly.io**: equally good. Render chosen for slightly simpler disk model.
- **Self-hosted / VPS**: more control but more ops. Not worth it for a personal tool.

### Consequences
- Render free tier spins down after 15 min idle, ~30s cold start. Acceptable for personal use.
- If cold starts become annoying, upgrade to a paid tier.

---

## ADR-001: One LaTeX template, refined; not multiple

**Date:** 2026-05-24
**Status:** Accepted

### Context
The user has historically used one LaTeX template across ten months of resumes, with minor tweaks. We could keep this or support a library of templates.

### Decision
One template. Stored at `corpus/templates/resume.tex.j2`. Refinements go to this file, not to siblings.

### Reasoning
- The template is well-tuned over ten months of use.
- Multiple templates create choice-paralysis and divide attention. The variance that matters is content, not visual style.
- A single template can be tested rigorously for one-page compilation.

### Consequences
- If a specific company explicitly requires a different format (e.g., Europass), that's a manual override, not a system feature.
