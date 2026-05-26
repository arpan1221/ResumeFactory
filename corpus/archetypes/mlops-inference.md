---
archetype: mlops_inference
description: AI infrastructure, model serving, inference optimization, observability. Building the platform that other ML/AI engineers use.
---

## Lead with

- Cloud2 Labs first. vLLM, TGI, FastAPI serving layers, RouteLLM matrix-factorization routing, the Langfuse/LangSmith/Grafana observability stack.
- The 45s → 0.25s latency reduction at Parcyl (also an MLOps win, via routing).
- 80% optimal model selection from RouteLLM validation.

## De-emphasize

- The agent-building / product-feature framing of Parcyl. For MLOps roles, foreground the platform work (routing, ETL, observability) not the product work (ScoutGPT features).
- Research papers and the RUCI Lab unless the role explicitly values applied research.

## Section order

1. Experience: Cloud2 Labs first if the role is pure infra; Parcyl first if the role is more "AI engineer building infra-grade systems"
2. Projects: ChatMap (multi-agent infra), Foldex (RAG infra), Research Paper Recommender (search infra)
3. Education
4. Skills (heavy on infra stack)
5. Publications (drop first on overflow)

## Action verbs to favor

- Instrumented, Deployed, Orchestrated, Constructed, Enforced

## Keywords often in JDs for this archetype

- "vLLM", "TGI", "Triton", "Ray Serve"
- "Inference", "serving", "model deployment"
- "GPU", "CUDA", "quantization"
- "Observability", "tracing", "metrics", "Langfuse", "LangSmith"
- "Cost optimization", "model routing"
- "Kubernetes", "Docker", "containers"
- "MLOps", "ML platform"

## Specific framing to use

- Lead Cloud2 Labs entry with the RouteLLM 80% validation result and the observability stack.
- Frame the Parcyl latency win as a model-routing win (which it was) rather than as agent-engineering.
- Mention BuildKit, Docker, sovereign deployment patterns where relevant.

## Specific framing to avoid

- Don't claim heavy Kubernetes production experience unless the JD specifically demands it and the corpus supports it (it doesn't, deeply).
- Don't claim Triton Inference Server unless the corpus supports it (it doesn't).
