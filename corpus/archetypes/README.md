# Archetype Playbooks

Each archetype has a playbook (`<archetype>.md`) that tells the generator:

1. **Lead with** — which experience to foreground
2. **De-emphasize** — what to push down or omit
3. **Section order** — explicit order of resume sections
4. **Action verbs to favor** — for variety and voice match
5. **Keywords often in JDs for this archetype** — primes the scorer's keyword check
6. **Specific framing to use / avoid** — concrete dos and don'ts

## Archetypes

| File | When to use |
|---|---|
| `founding-engineer.md` | First or early engineering hires at seed/Series A startups |
| `mlops-inference.md` | AI infra, model serving, inference optimization, observability |
| `research-ds.md` | Research-leaning data scientist or research engineer |
| `gis.md` | Geospatial, mapping, urban analytics, location intelligence |
| `chip-adjacent.md` | Electronics, VLSI, hardware-adjacent ML, EDA + ML |
| `civic-gov.md` | Government, civic tech, public sector, transportation |
| `general-ai-eng.md` | Catch-all when none of the above clearly fits |

The classifier reads each playbook's frontmatter `description` field at startup to know which archetypes exist and how to route. The full body of the chosen playbook is retrieved and passed to the generator as context.
