# Build stage
FROM python:3.11-slim AS builder

WORKDIR /build
COPY pyproject.toml ./
RUN pip install --no-cache-dir --upgrade pip uv && \
    uv pip install --system --no-cache .

# Runtime stage with LaTeX
FROM python:3.11-slim

# Install TeX Live (minimal but complete enough for our template)
# texlive-latex-extra includes paracol and other packages we use
RUN apt-get update && \
    apt-get install -y --no-install-recommends \
        texlive-latex-base \
        texlive-latex-recommended \
        texlive-latex-extra \
        texlive-fonts-recommended \
        texlive-fonts-extra \
        lmodern \
        poppler-utils \
        git \
        ca-certificates \
        curl && \
    rm -rf /var/lib/apt/lists/*

# Copy installed Python packages from builder
COPY --from=builder /usr/local/lib/python3.11/site-packages /usr/local/lib/python3.11/site-packages
COPY --from=builder /usr/local/bin /usr/local/bin

WORKDIR /app

# Copy application code
COPY app/ ./app/
COPY corpus/ ./corpus/
COPY scripts/ ./scripts/

# Persistent data lives at /data
ENV CORPUS_DIR=/app/corpus
ENV OUTPUT_DIR=/data/outputs
ENV LANCEDB_DIR=/data/lancedb

EXPOSE 8000

# Healthcheck
HEALTHCHECK --interval=30s --timeout=10s --start-period=20s --retries=3 \
    CMD curl -fsS http://localhost:8000/healthz || exit 1

# Reindex on every container start so a fresh deploy picks up corpus changes
CMD ["sh", "-c", "python scripts/reindex.py && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
