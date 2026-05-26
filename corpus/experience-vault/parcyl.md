---
role: First/Founding Full Stack AI Engineer
company: Parcyl.ai (formerly Syndnet)
start_date: 2024-08
end_date: present
location: Austin, TX
archetype_tags: [founding_engineer, mlops_inference, general_ai_eng, gis]
stack:
  - langchain
  - langgraph
  - duckdb
  - motherduck
  - nestjs
  - typescript
  - react
  - snowflake
  - dagster
  - mapbox
  - deck.gl
  - anthropic
  - openai
---

## Headline framing

- approved_phrasing: I was the first engineering hire at Parcyl, and the surface area was huge: an agentic AI app, millions of rows of real estate and GIS data, and the cloud infrastructure under it, all owned by me.
  - tags: [framing, ownership]
  - archetypes: [founding_engineer]

## Architecture and systems

- Architected ScoutGPT and Cortex, agentic commercial real estate AI platforms on LangChain and LangGraph over a DuckDB OLAP backend handling 200M+ rows across 14 tables.
  - tags: [agentic, langchain, langgraph, duckdb, real-estate]
  - metric: "200M+ rows across 14 tables"
  - archetypes: [founding_engineer, general_ai_eng]

- Reduced agent query latency from 45-60 seconds to 0.25 seconds by instrumenting an intelligent model routing layer that classifies queries by complexity and dispatches to the cheapest sufficient model.
  - tags: [performance, routing, latency, cost-optimization]
  - metric: "45-60s to 0.25s"
  - archetypes: [founding_engineer, mlops_inference]
  - signature: true

- Orchestrated the full ETL pipeline from Snowflake into Dagster jobs that materialize into DuckDB and MotherDuck for analytical queries from the AI agent.
  - tags: [etl, snowflake, dagster, duckdb, motherduck]
  - archetypes: [founding_engineer, mlops_inference]

- Constructed the NestJS and TypeScript backend serving the agentic platform, including streaming responses, tool-call routing, and per-tenant access controls.
  - tags: [backend, nestjs, typescript, streaming]
  - archetypes: [founding_engineer]

- Deployed the React frontend for the analyst-facing experience, integrating Mapbox and deck.gl for geospatial visualization of commercial real estate data.
  - tags: [frontend, react, mapbox, deck.gl, gis]
  - archetypes: [founding_engineer, gis]

## Process and velocity

- Enforced a spec-driven development workflow using the BMAD methodology, cutting feature cycle time from approximately 2 weeks to approximately 3 days.
  - tags: [process, bmad, velocity]
  - metric: "2 weeks to 3 days"
  - archetypes: [founding_engineer]
  - signature: true

## Stack details (do not invent beyond this)

- Backend: NestJS + TypeScript
- Frontend: React (NOT Next.js)
- Data: Snowflake source, Dagster orchestration, DuckDB and MotherDuck analytical store
- Agent framework: LangChain + LangGraph
- LLM providers: Anthropic, OpenAI (model routing across both)
- GIS visualization: Mapbox + deck.gl
- Hosting: cloud (do not name a specific cloud provider unless asked to verify)

## Do-not-claim

- azure_experience: Parcyl does not use Azure.
- microsoft_ecosystem: not used.
- ab_testing_at_parcyl: not built.
- qdrant_at_parcyl: not used (DuckDB only).
- postgis_at_parcyl: not used (DuckDB only).
- parcyl_backend_python: backend is NestJS/TypeScript.
- parcyl_backend_fastapi: backend is NestJS/TypeScript.
- parcyl_frontend_nextjs: frontend is React.
- kubernetes_at_parcyl: not used.
- built_bmad: BMAD was adopted, not built by Arpan.
- managed_team_at_parcyl: Arpan is first engineering hire; do not imply leadership of a team.
