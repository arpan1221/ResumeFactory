---
role: ML Research Engineer
company: Rutgers Urban & Civic Informatics Lab (RUCI)
start_date: 2024-02
end_date: 2025-12
location: New Brunswick, NJ
archetype_tags: [research_ds, civic_gov]
stack:
  - pytorch
  - python
  - spark
  - pyspark
  - numpy
  - scipy
  - pandas
notes_for_generator: |
  This role is TRADITIONAL STATISTICAL ML ONLY. No LLMs, no GenAI, no transformers
  for text. Deep hurdle models, IPF algorithms, CTABGAN synthetic data, Spark
  pipelines. Never claim LLM work for this role.
---

## Modeling

- Architected deep hurdle models in PyTorch for sparse count prediction in urban-mobility data, improving accuracy from 55% to 75% over the prior baseline.
  - tags: [pytorch, hurdle-model, deep-learning, statistical]
  - metric: "55% to 75% accuracy"
  - archetypes: [research_ds, civic_gov]
  - signature: true

- Orchestrated a 6x speedup of the iterative proportional fitting (IPF) algorithm by rewriting the inner loop with vectorized NumPy and pre-allocated tensors, removing Python-level iteration.
  - tags: [optimization, ipf, numpy, performance]
  - metric: "6x speedup"
  - archetypes: [research_ds]
  - signature: true

- Constructed a CTABGAN-based synthetic data generation pipeline for tabular urban data, enabling downstream model development without releasing raw demographic records.
  - tags: [synthetic-data, ctabgan, privacy]
  - archetypes: [research_ds]

## Pipelines

- Deployed a Spark pipeline for processing large urban mobility datasets, reducing total computation time by 80% versus the prior pandas-based approach.
  - tags: [spark, pyspark, pipeline, performance]
  - metric: "80% computation reduction"
  - archetypes: [research_ds, mlops_inference]

## Stack details (constrains generator)

- ML: PyTorch (no transformers / no LLMs / no HuggingFace models)
- Stats: NumPy, SciPy, statsmodels
- Data: pandas, Spark / PySpark

## Do-not-claim

- llm_work_at_ruci: this role did NOT involve LLMs or transformers.
- huggingface_transformers: not used.
- generative_ai_at_ruci: not done.
- production_deployment_at_ruci: this is a research lab, not a production system.
