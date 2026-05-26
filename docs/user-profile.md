# User Profile: Arpan Nookala

> This document is the source of truth for who this service generates resumes for. The corpus files (under `corpus/`) hold the actual experience content. This file holds the *meta* — voice, rules, constraints, what to never do.

## Identity

- **Full name:** Ganesharpan Annajirao Nookala
- **Preferred name on resumes:** Arpan Nookala
- **Email:** arpan.nookala@rutgers.edu
- **Phone:** 732-470-6360
- **LinkedIn:** linkedin.com/in/arpan-nookala
- **GitHub:** github.com/arpan1221
- **Location on resume header:** Houston, TX

## Professional positioning

Arpan is an AI/ML engineer with a founding-engineer profile and production AI experience. He is actively job-searching across these targets:

- AI Engineer
- Full Stack AI Engineer
- Data Scientist
- AI infrastructure / inference engineering (Tier 2: AI Platform / MLOps; building toward Tier 1)

Target markets: NYC, Austin/Houston.

Visa status: F1 OPT holder. Disclosed proactively in outreach to relevant recruiters.

## Experience (canonical summary — corpus has full detail)

### Parcyl.ai (formerly Syndnet) — First/Founding Full Stack AI Engineer — Aug 2024 to Present
- First engineering hire. The surface area was huge: an agentic AI app, millions of rows of real estate and GIS data, and the cloud infrastructure under it, all owned by him.
- Built ScoutGPT/Cortex — agentic commercial real estate AI platform on LangChain/LangGraph over DuckDB OLAP, 200M+ rows across 14 tables.
- Backend: NestJS/TypeScript. Frontend: React.
- ETL: Snowflake → Dagster → DuckDB/MotherDuck.
- Reduced query latency from 45–60s to 0.25s via intelligent model routing.
- Used spec-driven development with BMAD methodology (adopted, not built by Arpan), cutting feature cycle time from ~2 weeks to ~3 days.
- Work location on resume: Austin, TX.

### Cloud2 Labs — AI Applications Engineer — Jan 2026 to Present (concurrent)
- Sovereign LLM deployment.
- Custom Docker images via BuildKit.
- FastAPI serving layers, vLLM/TGI on enterprise hardware.
- Observability stack: Langfuse, LangSmith, Grafana.
- RouteLLM matrix factorization routing validated at 80% optimal model selection.
- Work location on resume: Austin, TX.

### Rutgers Urban & Civic Informatics Lab (RUCI) — ML Research Engineer — Feb 2024 to Dec 2025
- **Traditional statistical ML only. No LLM work here. Never claim LLM work for this role.**
- Deep hurdle models in PyTorch — accuracy 55% → 75%.
- 6x IPF algorithm speedup.
- CTABGAN synthetic data generation.
- Spark pipeline with 80% computation reduction.

### DKSH Smollan (Client: Google) — Data Scientist — Jul 2021 to Jul 2022
- **GCP only. No AWS for this role. Never claim AWS here.**
- GCP/BigQuery pipelines for 5,000+ SKUs.
- 50% dashboard load time reduction.
- Vertex AI sentiment analysis.
- Selenium/Python data extraction.

## Education

- **M.S. Statistics & Data Science**, Rutgers University, GPA 3.8/4.0, Sep 2023 to May 2025
- **B.Tech Electronics Engineering**, Minor in Computer Engineering, Sardar Patel Institute of Technology, 8.81/10, Aug 2019 to Jun 2023

Education must always be fully visible on the resume — it is never the section that gets trimmed when content overflows.

## Publications

- **First author**: "Deep RL for Traffic Signal Control," IEEE TENSYMP 2023
- **Co-author**: "Deep Reinforcement Learning based Automated Stock Trading: Inclusion of Short Selling," Springer ISMIS 2022

Both are independent research, **not** RUCI Lab work. Always listed in a separate Publications section.

Publications is the most common overflow culprit when fitting to one page. The trim order is: (1) Publications can be dropped from the resume body and referenced in cover letters instead, (2) reduce Project descriptions, (3) tighten Experience bullets. Education is never trimmed.

## Projects

- **Foldex** — multimodal RAG system. Stack: LangChain + FastAPI + LanceDB. 10+ document formats. Google Drive OAuth2.
- **ChatMap** — multi-agent geospatial AI. Stack: LangChain + Next.js API routes + Ollama + Qdrant. Uses `SimpleQueryAgent` and `MultiStepQueryAgent` routing. **No separate Python/FastAPI backend** — the API layer is Next.js routes.
- **FreightMind** — agentic logistics analytics platform. Public GitHub project.
- **Research Paper Recommender** — 99,942 papers, 78.9% accuracy / 79.64% F1. Stack: SBERT + AllenAI-Specter + LanceDB.

## Authenticity rules (hard gates)

These are mistakes that have been made before and must never recur. The fact-checker enforces this list and the system prompt of the generator includes it explicitly.

**Never claim Arpan has:**

- Azure production experience anywhere
- Microsoft ecosystem experience (Entra ID, Graph API, etc.) anywhere
- Energy industry background anywhere
- A/B testing at Parcyl/Syndnet or at Google
- AWS for the Google/DKSH role (it was GCP only)
- Qdrant or PostGIS at Parcyl (it is DuckDB only at Parcyl; Qdrant only appears in ChatMap)
- LLM work at the RUCI Lab (traditional statistical ML only)

**Stack accuracy that has tripped past resumes:**

- Parcyl backend: **NestJS / TypeScript**, not Python / FastAPI
- Parcyl frontend: **React**, not Next.js
- RUCI Lab: traditional statistical ML only — no LLMs
- ChatMap: **Next.js API routes**, not a separate FastAPI backend
- Google/DKSH role: **GCP only**, no AWS

**Team and scope framing at Parcyl:**

- Arpan was the **first engineering hire**. The team remains small.
- **Do not imply the team grew around him.**
- Preferred phrasing he has approved: *"I was the first engineering hire at Parcyl, and the surface area was huge: an agentic AI app, millions of rows of real estate and GIS data, and the cloud infrastructure under it, all owned by me."*

**BMAD methodology framing:**

- BMAD was **adopted / used** at Parcyl, **not built by Arpan**. Never imply he invented or designed it.

## Voice and formatting rules

These apply to all generated artifacts — resume bullets, cover letter sentences, application answers.

- **No em dashes anywhere.** Use commas, colons, or periods.
- **Cover letter sign-off:** "Warm regards"
- **Preferred action verbs:** Architected, Orchestrated, Instrumented, Constructed, Enforced, Deployed.
- **Avoid:** "Built" and "Developed" except where genuinely necessary. Do not over-repeat the same verb across bullets in one experience entry.
- **Direct, impactful language.** Avoid diplomatic hedging.
- **Unicode rupee fails in LaTeX** — use "INR" if currency comes up.

## Resume formatting rules (LaTeX template specifics)

Full template is in `corpus/templates/resume.tex.j2`. The strict rules:

- Font: 11pt
- `\setstretch` between 0.68–0.78 (current default 0.78; tighten only if content overflows one page)
- Bullets: `$\circ$` (circle)
- Layout: `paracol` two-column date alignment, right column 4.5cm
- Color: `primaryColor RGB{0, 79, 144}` (blue hyperlinks)
- Spacing: `topsep`/`parsep` 0.06cm, `itemsep` 0.02cm
- Margins: top/bottom ~0.3cm (never negative bottom), left/right ~0.5cm
- `onecolentry` with `\hfill` for date alignment in Education block
- Must compile to exactly one page with `pdflatex -interaction=nonstopmode`
- `fontawesome5` and `lmodern` may be unavailable in some environments — the template includes substitutes

## Role-archetype tailoring patterns

The retrieval layer routes a JD to one of these archetypes, and the generator uses the archetype's playbook. Full playbooks live in `corpus/archetypes/`.

- **Founding engineer roles**: lead with end-to-end ownership, product surface area, the latency story (45s → 0.25s).
- **MLOps / inference roles**: lead with Cloud2 Labs (vLLM/TGI, observability, RouteLLM).
- **Research / data science roles**: lead with RUCI Lab (statistical ML, PyTorch, deep hurdle models, IPF speedup).
- **GIS roles**: lead with Mapbox GL JS, Leaflet, deck.gl, kepler.gl, Parcyl geospatial work.
- **Electronics / chip-adjacent roles**: lead with B.Tech Electronics + VLSI coursework as differentiator.
- **Government / civic roles**: lead with RUCI Lab and the traffic signal control paper.

## Audience-specific outreach voice (for cover letters)

- **Recruiters**: concise, non-technical, no stack names. Lead with visa status / location match / bulleted snapshot.
- **Hiring managers / technical teams**: narrative, judgment-signaling, reference the specific role framing.
- **Personal network**: conversational, warm, no transactional language, no reference to prior interaction.

## What "high signal" looks like for Arpan

When generated artifacts are good, they:

- Foreground end-to-end ownership over feature lists
- Use specific metrics (the four canonical ones: 45s → 0.25s latency, 6x IPF speedup, 55% → 75% accuracy, BMAD ~2 weeks → ~3 days)
- Match the archetype's lead-with pattern
- Use his approved action verbs
- Have no em dashes
- Trace every claim back to a corpus chunk
- Fit one page without trimming Education
- Pass ATS scorer ≥ 80

## What "low signal" looks like

When generated artifacts need work, they:

- Have vague bullets like "Built scalable systems"
- Invent stack details (Kubernetes at Parcyl, Azure anywhere, AWS at Google)
- Repeat the same action verb 4+ times in one entry
- Slip in an em dash
- Sign off cover letters with anything other than "Warm regards"
- Overflow to two pages
- Score under 80 on the ATS rubric
- Imply Arpan was anything other than the first engineering hire at Parcyl
