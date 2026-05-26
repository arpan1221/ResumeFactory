---
role: AI Applications Engineer
company: Cloud2 Labs
start_date: 2026-01
end_date: present
location: Austin, TX
archetype_tags: [mlops_inference, general_ai_eng]
stack:
  - vllm
  - tgi
  - fastapi
  - docker
  - buildkit
  - langfuse
  - langsmith
  - grafana
  - routellm
---

## Sovereign deployment

- Architected sovereign LLM deployment patterns for enterprise customers requiring on-premise inference, packaging models with custom Docker images via BuildKit for reproducible builds.
  - tags: [sovereign, on-premise, docker, buildkit]
  - archetypes: [mlops_inference]

- Constructed FastAPI serving layers in front of vLLM and TGI runtimes on enterprise GPU hardware, exposing OpenAI-compatible endpoints to internal customers.
  - tags: [fastapi, vllm, tgi, inference]
  - archetypes: [mlops_inference, general_ai_eng]

## Observability and routing

- Instrumented an observability stack combining Langfuse, LangSmith, and Grafana to give product teams visibility into model latency, token usage, and prompt-level traces.
  - tags: [observability, langfuse, langsmith, grafana]
  - archetypes: [mlops_inference]

- Deployed a RouteLLM matrix-factorization routing layer, validated at 80% optimal model selection in offline evaluation, to direct queries to the cheapest sufficient model.
  - tags: [routing, routellm, cost-optimization]
  - metric: "80% optimal model selection"
  - archetypes: [mlops_inference]

## Stack details

- Inference runtimes: vLLM, TGI
- Serving: FastAPI
- Containerization: Docker with BuildKit
- Observability: Langfuse + LangSmith + Grafana
- Routing: RouteLLM (matrix factorization variant)

## Do-not-claim

- azure_experience: not used
- aws_lambda: not used in this role
- kubernetes: minimal exposure; do not lead with this
