# Runbook

## First-time local setup

```bash
git clone <repo> resume-factory
cd resume-factory

# Python environment (uv recommended; pip works too)
uv sync                            # or: python -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"

# Environment variables
cp .env.example .env
# Edit .env and fill in:
#   ANTHROPIC_API_KEY=...
#   VOYAGE_API_KEY=...
#   RESUME_FACTORY_KEY=...         # the API key clients send in Authorization header
#   CORPUS_DIR=./corpus
#   OUTPUT_DIR=./outputs
#   LANCEDB_DIR=./.lancedb

# LaTeX (macOS)
brew install --cask mactex-no-gui   # ~4GB, large but complete
# LaTeX (Ubuntu/Debian)
sudo apt-get install texlive-latex-base texlive-latex-recommended texlive-fonts-recommended

# Verify LaTeX
which pdflatex && pdflatex --version

# Build the index from the corpus
make index

# Run the dev server
make dev
```

Test:

```bash
curl -X POST http://localhost:8000/generate \
  -H "Authorization: Bearer $(grep RESUME_FACTORY_KEY .env | cut -d= -f2)" \
  -H "Content-Type: application/json" \
  -d @scripts/sample_payload.json

# Note the job_id, then poll:
curl http://localhost:8000/jobs/<job_id> \
  -H "Authorization: Bearer ..."
```

## Render deployment

The repo includes `render.yaml` for blueprint deployment.

1. Push the repo to GitHub (private repo).
2. In Render dashboard: New → Blueprint → connect this repo.
3. Render reads `render.yaml` and provisions:
   - One web service (FastAPI, Docker)
   - One persistent disk (mounted at `/data`) for LanceDB and outputs
4. Set environment variables in the Render dashboard:
   - `ANTHROPIC_API_KEY`
   - `VOYAGE_API_KEY`
   - `RESUME_FACTORY_KEY`
   - `CORPUS_REPO_URL` (the git URL of the corpus repo, if separate)
   - `CORPUS_REPO_TOKEN` (deploy token for read access)
5. First deploy will build the Docker image (~5 min — TeX Live is large) and run `scripts/reindex.py` as the start command's first step.

### Free tier caveat
The Render free tier spins services down after 15 min idle. First request after idle takes ~30s for cold start. For a personal tool used a few times a day, this is fine. To eliminate it, upgrade to the $7/month "Starter" tier.

### Persistent disk size
Start with 1 GB. LanceDB + outputs + cached LaTeX intermediates fit comfortably in well under that. If you keep every generated PDF for years, you may grow into 5 GB eventually.

## Reindexing

When the corpus changes:

```bash
# Locally:
make index

# On Render: trigger a webhook
curl -X POST https://<your-service>.onrender.com/admin/reindex \
  -H "Authorization: Bearer $RESUME_FACTORY_KEY"
```

The corpus is also pulled fresh from git on every Render deploy.

## iOS Shortcut setup

1. Open Shortcuts app, create new shortcut.
2. Add action: "Get Contents of URL"
   - URL: `https://<your-service>.onrender.com/generate`
   - Method: POST
   - Headers: `Authorization: Bearer <RESUME_FACTORY_KEY>`, `Content-Type: application/json`
   - Body (JSON):
     ```json
     {
       "job_description": "(Ask for input each time)",
       "notes": "(Ask for input each time, optional)"
     }
     ```
3. Add action: "Get Dictionary Value" → key `job_id`.
4. Add action: "Wait" → 60 seconds (the pipeline typically completes in 45–75s).
5. Add action: "Get Contents of URL" → `https://<service>/jobs/<job_id>` with the auth header.
6. Add action: "Get Dictionary Value" → key `artifacts.resume_pdf`.
7. Add action: "Show Notification" with the URL.
8. (Optional) Add action: "Open URL" to view the PDF immediately.

Add the shortcut to the home screen and/or share sheet.

A polished version that polls with backoff instead of fixed-wait is in `docs/shortcuts.md`.

## Monitoring

There is no fancy observability stack. There is:

- `GET /healthz` returns 200 if Anthropic and Voyage are reachable and LanceDB opens.
- `GET /metadata` returns corpus stats. Use this to verify indexing after a deploy.
- Logs in Render dashboard show every request, every LLM call's token count, and any errors.
- Per-job artifacts directory has a `log.jsonl` with each pipeline stage's timing and cost.

If you want LangSmith or Langfuse later, wire them through `app/agents/_client.py`. Not v1.

## Common failures

### Service won't start: "Failed to load LanceDB"
Most likely: corpus directory empty or persistent disk not mounted. Check:
```bash
ls -la /data/lancedb     # should have .lance files
```
Fix: `python scripts/reindex.py`.

### Generation fails with "prohibited claim detected"
This is working as intended. The fact-checker found a hard-blocked claim (Azure, AWS-at-Google, etc.). Look at the `flags` field in the job result to see which one.

If the claim is actually valid (e.g., the experience vault has been updated but the prohibited list is stale), update both: add the corrected fact to the experience vault, and update the prohibited list in `docs/user-profile.md` + the fact-checker prompt.

### PDF compiles but is two pages
Check the orchestrator log — did the trim refinement pass run? If it ran and the result is still two pages, the corpus probably has too much content for the current target role. Options:
- Tighten `\setstretch` from 0.78 toward 0.68 (in the template; one-off).
- Manually drop the Publications section for this run.
- Edit the experience vault to make bullets more concise.

### "Index out of date" warnings
Push the corpus changes, then either redeploy (which reindexes) or hit `/admin/reindex`.

## Costs to watch

- Anthropic API: monitor at console.anthropic.com. Set a budget alert at $50/month.
- Voyage AI: set up at dash.voyageai.com. Embeddings are cheap (< $1/month at expected volume) but worth tracking.
- Render: $0 on free tier, $7/month on Starter. Persistent disk is included up to a certain size.

## Backup and recovery

- Corpus lives in git. That is the backup.
- LanceDB is rebuilt from corpus by `make index`. Losing it is annoying, not disastrous.
- Generated artifacts on the Render persistent disk are also committed to git on every successful run (see `app/storage/git_writer.py`). Losing the disk loses cache, not data.
