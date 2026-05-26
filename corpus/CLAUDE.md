# corpus/ — Source of truth

> The corpus is the single source of truth for what gets generated. Code reads from here; nothing mutates content here at runtime *except* write-back from successful runs, which only appends to specific subdirectories.

## Layout

```
corpus/
├── experience-vault/      ← canonical experience bullets (you edit these by hand)
│   ├── parcyl.md
│   ├── cloud2-labs.md
│   ├── ruci-lab.md
│   ├── dksh-google.md
│   ├── projects.md
│   ├── education.md
│   ├── publications.md
│   └── skills.md
├── archetypes/            ← role-archetype playbooks (you edit these by hand)
│   ├── founding-engineer.md
│   ├── mlops-inference.md
│   ├── research-ds.md
│   ├── gis.md
│   ├── chip-adjacent.md
│   ├── civic-gov.md
│   └── general-ai-eng.md
├── templates/
│   ├── resume.tex.j2      ← the one LaTeX template
│   └── cover_letter.tex.j2
├── past-resumes/          ← append-only; system writes here on successful runs
│   └── YYYY-MM-DD-{company}-{role}/
│       ├── resume.tex
│       ├── resume.pdf
│       ├── job_description.md
│       └── metadata.yaml
├── past-cover-letters/    ← append-only
│   └── YYYY-MM-DD-{company}-{role}/
└── past-answers/          ← append-only
    └── YYYY-MM-DD-{company}-{role}/
```

## Schema: experience-vault files

Each file starts with YAML frontmatter, then has H2 sections for groupings of bullets.

```markdown
---
role: First/Founding Full Stack AI Engineer
company: Parcyl.ai (formerly Syndnet)
start_date: 2024-08
end_date: present
location: Austin, TX
archetype_tags: [founding_engineer, mlops_inference, general_ai_eng]
stack: [langchain, langgraph, duckdb, nestjs, typescript, react, snowflake, dagster, motherduck]
---

## Headline framing

- approved_phrasing: I was the first engineering hire at Parcyl, and the surface area was huge: an agentic AI app, millions of rows of real estate and GIS data, and the cloud infrastructure under it, all owned by me.

## Architecture & systems

- Architected ScoutGPT/Cortex, an agentic commercial real estate AI platform on LangChain/LangGraph over DuckDB OLAP handling 200M+ rows across 14 tables.
  - tags: [agentic, langchain, langgraph, duckdb, real-estate]
  - metric: 200M+ rows, 14 tables
  - archetypes: [founding_engineer, general_ai_eng]

- Reduced query latency from 45–60s to 0.25s through intelligent model routing.
  - tags: [performance, routing, latency]
  - metric: "45-60s → 0.25s"
  - archetypes: [founding_engineer, mlops_inference]
  - signature: true   # this is one of the four canonical signature metrics

## Stack details (do not invent beyond this)

- Backend: NestJS / TypeScript
- Frontend: React
- Data: Snowflake → Dagster → DuckDB / MotherDuck

## Do-not-claim

- Azure (not used at Parcyl)
- Kubernetes (not used at Parcyl)
- Qdrant / PostGIS (not at Parcyl — DuckDB only)
- A/B testing infrastructure (not built at Parcyl)
- Next.js (frontend is React)
- Python/FastAPI backend (backend is NestJS)
```

## Schema: archetype playbooks

```markdown
---
archetype: founding_engineer
description: First engineering hires at small startups; end-to-end ownership; product-driven; small teams.
---

## Lead with

- End-to-end ownership framing.
- The 45s → 0.25s latency story from Parcyl.
- "First engineering hire" framing.

## De-emphasize

- Research projects.
- Sole research papers unless they're directly applicable to the role's domain.

## Section order

1. Experience (Parcyl first, then Cloud2 Labs if relevant)
2. Education
3. Projects (Foldex, ChatMap, FreightMind in that order)
4. Publications (only if room; first to drop on overflow)
5. Skills

## Action verbs to favor

- Architected, Orchestrated, Owned, Deployed, Constructed

## Keywords that often appear in JDs for this archetype

- "End to end", "ownership", "0 to 1", "founding", "first engineer", "scrappy"
- "Full stack", "production AI", "agentic", "RAG", "LLM apps"
```

## Schema: past-resume metadata.yaml

```yaml
generated_at: 2026-04-15T14:30:00Z
job_description_excerpt: "Senior AI Engineer at Acme..."
company: Acme Corp
role_title: Senior AI Engineer
archetype: founding_engineer
ats_score: 88
fact_check_passed: true
refinement_passes: 1
submitted: true              # set later if user marks this as submitted
submitted_edits_diff: null   # populated if user submitted an edited version
```

## Rules for editing

1. **Edits go in `experience-vault/` and `archetypes/`.** Past-resumes and past-cover-letters are append-only system outputs — do not hand-edit them. If you want to change how Parcyl is framed, change `experience-vault/parcyl.md` and re-run a few sample JDs to verify.

2. **Every bullet must have a metric or a specific deliverable.** "Built scalable systems" is not allowed. The four canonical signature metrics (45s→0.25s, 6x IPF, 55%→75%, BMAD 2wk→3d) should appear in their respective files with `signature: true`.

3. **The do-not-claim list per role is a hard contract.** The fact-checker reads it. Adding to this list closes off future invention; removing from it should be deliberate and documented in `docs/decisions.md`.

4. **Frontmatter `stack` is what the system considers true.** If Kubernetes isn't in the stack list for Parcyl, no resume will claim Kubernetes at Parcyl.

5. **Approved verbatim phrasings** (like the "first engineering hire" sentence) live in files with `approved_phrasing:` and are retrieved as exact strings — the generator should not paraphrase them.

## Re-indexing after edits

```bash
make index
```

Or, if you've enabled the admin endpoint on Render:
```bash
curl -X POST https://<service>/admin/reindex -H "Authorization: Bearer $KEY"
```

## What lives elsewhere

- The actual prohibited-claim *list* lives in `docs/user-profile.md` (human-readable) and in `app/prompts/fact_checker.md` (machine-readable, the prompt). The per-file `do-not-claim` sections here are scoped to specific roles; the global list is in the prompt.
