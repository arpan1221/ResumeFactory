.PHONY: help install dev index test lint typecheck clean docker-build docker-run

help:
	@echo "make install       Install dependencies (uv preferred, pip fallback)"
	@echo "make dev           Run FastAPI dev server with reload"
	@echo "make index         Build LanceDB index from corpus/"
	@echo "make test          Run pytest"
	@echo "make lint          Run ruff"
	@echo "make typecheck     Run mypy"
	@echo "make clean         Remove build artifacts and caches"
	@echo "make docker-build  Build the production Docker image"
	@echo "make docker-run    Run the Docker image locally"

install:
	@command -v uv >/dev/null 2>&1 && uv sync || pip install -e ".[dev]"

dev:
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

index:
	python scripts/reindex.py

test:
	pytest -v

lint:
	ruff check app/ tests/ scripts/

typecheck:
	mypy app/

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache __pycache__ */__pycache__ */*/__pycache__
	find . -type d -name __pycache__ -exec rm -rf {} +

docker-build:
	docker build -t resume-factory:latest .

docker-run:
	docker run --rm -p 8000:8000 --env-file .env -v $(PWD)/corpus:/app/corpus -v $(PWD)/outputs:/data/outputs -v $(PWD)/.lancedb:/data/lancedb resume-factory:latest
