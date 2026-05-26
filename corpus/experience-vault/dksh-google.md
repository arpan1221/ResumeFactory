---
role: Data Scientist
company: DKSH Smollan (Client: Google)
start_date: 2021-07
end_date: 2022-07
location: Bengaluru, India
archetype_tags: [research_ds, general_ai_eng]
stack:
  - gcp
  - bigquery
  - vertex-ai
  - python
  - selenium
notes_for_generator: |
  This is the Google client role. GCP ONLY. No AWS. No Azure. Never claim AWS
  for this role.
---

## Analytics

- Architected GCP BigQuery pipelines for product analytics across 5,000+ SKUs, replacing fragmented spreadsheet-based reporting with queryable, source-of-truth tables.
  - tags: [bigquery, gcp, analytics]
  - metric: "5,000+ SKUs"
  - archetypes: [research_ds, general_ai_eng]

- Reduced dashboard load time by 50% by re-architecting query patterns and pre-aggregating common dimensions in BigQuery.
  - tags: [performance, bigquery, optimization]
  - metric: "50% dashboard load time reduction"
  - archetypes: [research_ds]

## ML

- Deployed a Vertex AI sentiment analysis workflow on user-generated text for product reviews, surfacing topic-level signal to product teams.
  - tags: [vertex-ai, sentiment-analysis, nlp]
  - archetypes: [research_ds, general_ai_eng]

## Data extraction

- Constructed a Selenium and Python web-scraping pipeline to ingest competitive pricing and stock data into the analytics layer.
  - tags: [selenium, python, scraping]
  - archetypes: [research_ds]

## Stack details

- Cloud: GCP only (never AWS for this role)
- Data: BigQuery
- ML: Vertex AI
- Extraction: Selenium + Python

## Do-not-claim

- aws_at_google_role: GCP only.
- ab_testing_at_google: not done.
- production_ml_at_scale: was analytics + sentiment, not a high-scale production ML system.
