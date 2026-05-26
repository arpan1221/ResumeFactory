# app/ — Service code

> Rules for writing code in this directory. Project-wide invariants are in the root `CLAUDE.md`.

## Architecture

- `main.py` — FastAPI app factory. Wires routes, middleware, startup hooks. Should be < 100 lines.
- `config.py` — Pydantic `Settings`. Loads from env. Imported everywhere; never reads env directly outside this module.
- `schemas.py` — Pydantic models passed *between* stages. The shared type vocabulary.
- `prompts/` — All LLM prompts as markdown files. See `_prompt_loader.py` for the format.
- `agents/` — One module per LLM-calling stage. Each module exposes one function that takes typed input and returns typed output.
- `retrieval/` — LanceDB, embeddings, chunking, hybrid search.
- `generation/orchestrator.py` — The single function that runs the pipeline end to end. No other module orchestrates stages.
- `latex/` — `.tex` rendering (Jinja) + `pdflatex` compile + page-count check.
- `storage/` — Disk writes, LanceDB write-back, git commit.
- `api/` — FastAPI routers and dependency injection.

## Rules

1. **One LLM call per agent module.** If a stage logically needs two LLM calls (e.g., classify + extract), put them in the same module with one public entry point. Do not scatter LLM calls.

2. **All LLM calls go through `app/agents/_client.py`.** Never `from anthropic import ...` outside that file. The client wrapper handles prompt caching, retries, cost tracking, and a single point to swap models if needed.

3. **Prompts are not Python literals.** They live in `app/prompts/<stage>.md`. Loaded via `_prompt_loader.load_prompt("stage_name", **variables)`.

4. **Stages return typed dataclasses, not dicts.** Use the models in `schemas.py`. New types go there, not scattered in agent files.

5. **No I/O in agent modules beyond the LLM call.** No file reads, no disk writes, no LanceDB queries. The orchestrator does that and passes results in. Agents are pure (in the LLM-determinism caveat sense).

6. **Errors propagate as typed exceptions.** Define them in `app/errors.py`. Don't raise raw `ValueError` from inside pipeline code.

7. **The orchestrator is allowed to be long.** Do not over-decompose it. Reading it top to bottom should let a human trace the full pipeline.

## Testing

- Anything in `agents/` gets a smoke test (calls the real LLM with a fixture) and a unit test (mocks the LLM).
- `orchestrator.py` gets an integration test that runs the full pipeline against a sample JD, with mocked LLM calls returning canned outputs.
- `retrieval/` gets a real LanceDB test against a small fixture corpus.
- `latex/` gets a real `pdflatex` test (skipped if not installed locally; CI runs it).
- `api/` gets HTTP-level tests with the test client.

## Naming conventions

- Modules: `snake_case.py`
- Public functions in agent modules: same name as the stage. `classifier.py` exposes `classify()`. `resume_generator.py` exposes `generate()`. Etc.
- Private helpers: `_leading_underscore`.
- Constants: `UPPER_SNAKE_CASE` at module level.
