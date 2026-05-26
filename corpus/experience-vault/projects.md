---
section: Projects
archetype_tags: [founding_engineer, general_ai_eng, mlops_inference, gis, research_ds]
---

## Foldex — Multimodal RAG

- Constructed Foldex, a multimodal RAG system supporting 10+ document formats with Google Drive OAuth2 ingestion, built on LangChain, FastAPI, and LanceDB.
  - tags: [rag, multimodal, langchain, fastapi, lancedb, google-drive, oauth2]
  - archetypes: [general_ai_eng, founding_engineer]
  - github: github.com/arpan1221/foldex

## ChatMap — Multi-agent geospatial AI

- Architected ChatMap, a multi-agent geospatial AI system that classifies natural-language queries through SimpleQueryAgent and MultiStepQueryAgent routing, built on LangChain, Next.js API routes, Ollama, and Qdrant.
  - tags: [multi-agent, geospatial, langchain, nextjs, ollama, qdrant, agent-routing]
  - archetypes: [general_ai_eng, gis, founding_engineer]
  - github: github.com/arpan1221/chatmap

## FreightMind — Agentic logistics analytics

- Deployed FreightMind, an agentic logistics analytics platform for freight pricing and routing insights.
  - tags: [agentic, logistics, analytics]
  - archetypes: [founding_engineer, general_ai_eng]
  - github: github.com/arpan1221/freightmind

## Research Paper Recommender

- Constructed a research paper recommender across 99,942 papers achieving 78.9% accuracy and 79.64% F1, using SBERT and AllenAI-Specter embeddings indexed in LanceDB.
  - tags: [recommender, sbert, allenai-specter, lancedb, semantic-search]
  - metric: "99,942 papers, 78.9% accuracy, 79.64% F1"
  - archetypes: [research_ds, general_ai_eng]

## Stack details

- ChatMap is **Next.js API routes**, NOT a separate FastAPI / Python backend.
- Foldex uses **FastAPI** for its backend (different project from ChatMap).
- Both use LanceDB or Qdrant respectively — they are different projects, do not mix stacks.

## Do-not-claim

- chatmap_separate_backend: ChatMap uses Next.js API routes, not Python/FastAPI.
- foldex_qdrant: Foldex uses LanceDB, not Qdrant.
