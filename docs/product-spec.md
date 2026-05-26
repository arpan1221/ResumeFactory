# Product Spec

## In one sentence

Paste a job description into a phone shortcut, get a tailored single-page resume PDF, a matching cover letter, and answers to common application questions, in under 90 seconds, all grounded strictly in Arpan's real experience.

## Goals

1. **Eliminate per-application tailoring time.** Manual tailoring takes 20–40 minutes per role. Target: under 90 seconds end-to-end, with output that's submission-ready 70–80% of the time and minor-tweak-ready the other 20–30%.

2. **Hard authenticity floor.** Every claim in every artifact traces back to a corpus chunk. Zero tolerance for embellishment, especially on the documented prohibited-claim list.

3. **Compounding corpus.** Every successful run adds to the corpus, so the next run for a similar role starts from a stronger scaffold than this one did.

4. **One-tap-from-anywhere trigger.** No laptop required. Paste JD into phone, get PDF link in notification.

## Non-goals

- Becoming a general-purpose resume tool for anyone other than Arpan.
- Beating a human reviewer at writing the highest-possible-quality resume. The target is "consistently good and submission-ready," not "occasionally brilliant."
- Eliminating Arpan's review entirely. The output is a near-final draft; he reviews before submitting.

## Success metrics

- **Time to PDF:** p50 < 60s, p95 < 90s
- **First-pass acceptance:** ≥ 70% of runs produce a resume that Arpan submits without edits
- **ATS score:** ≥ 85 on the internal rubric for ≥ 90% of runs
- **Fact-check pass:** 100%. (Not 99%. 100%. A single fabricated claim shipping to a recruiter is a serious failure mode.)
- **Cost per run:** < $0.80 in API spend (Anthropic + Voyage combined), with prompt caching active

## User stories

### "I just found a JD I want to apply to"
1. Arpan copies the JD text on his phone from LinkedIn / JobRight / company site.
2. Triggers the iOS Shortcut.
3. (Optional) Pastes any custom application questions the company asks.
4. Hits Run.
5. ~60–90 seconds later, gets a push notification with two PDF links and a JSON link for the answers.
6. Reviews the resume on his phone. If good, downloads and submits. If a bullet needs a tweak, opens the `.tex`, edits, recompiles locally, submits.

### "I want to see what the system did"
1. Arpan opens the `/jobs/{job_id}` URL on his laptop.
2. Sees:
   - Final resume PDF + `.tex`
   - Cover letter PDF + `.tex`
   - Application question answers
   - The classifier's archetype call + confidence
   - The retrieved chunks (which past resume was the scaffold, which experience bullets were pulled)
   - The fact-check report
   - The ATS score breakdown with missing-keyword list
3. Can use this view to spot patterns (e.g., "the classifier keeps misreading platform-engineer roles as founding-engineer; need a new archetype").

### "I want to refresh the corpus"
1. Arpan edits his experience vault markdown files in Obsidian (or directly in the git repo).
2. Pushes to the corpus repo.
3. A webhook (or `make index`) triggers reindex on the service.
4. Next run uses the updated content.

### "I submitted a tweaked version of what the system generated"
1. Arpan downloads the `.tex`, makes edits, submits the edited PDF.
2. Uploads the edited `.tex` back to the job's directory (via a `PATCH /jobs/{job_id}/final` endpoint or by committing to the corpus repo).
3. The system diffs generated vs. submitted, stores the diff as "preferred phrasing" data, indexes it, and biases future generations toward those phrasings.

## Inputs and outputs

### Input

```json
{
  "job_description": "...",            // required, plain text
  "questions": ["...", "..."],         // optional, list of application questions
  "company": "Acme Corp",              // optional, falls back to classifier's extraction
  "role_title": "Senior AI Engineer",  // optional, falls back to classifier
  "notes": "warm intro from X, mention Y"  // optional, free-form hints
}
```

### Output (when complete)

```json
{
  "job_id": "uuid",
  "status": "complete",
  "archetype": "founding_engineer",
  "ats_score": 88,
  "fact_check_passed": true,
  "refinement_passes": 1,
  "artifacts": {
    "resume_pdf": "https://...",
    "resume_tex": "https://...",
    "cover_letter_pdf": "https://...",
    "cover_letter_tex": "https://...",
    "answers_json": "https://...",
    "bundle_zip": "https://..."
  },
  "metadata": {
    "classifier": { "role_title": "...", "company": "...", "confidence": 0.92 },
    "scaffold_used": "past-resumes/2026-04-15-acme-founding-eng.tex",
    "missing_keywords": ["kubernetes"],
    "flags": []
  }
}
```

### Output (degraded)

If the system couldn't hit the quality bar (ATS < 85 after refinement, or page overflow couldn't be resolved, or compile errored), the response includes a `quality` field and `flags`:

```json
{
  "status": "complete",
  "quality": "degraded",
  "flags": [
    "page_overflow_after_trim",
    "missing_keyword_kubernetes_no_corpus_support"
  ],
  ...
}
```

The user sees these so they know what to look at before submitting.

## Trigger surfaces

| Surface | Status | Notes |
|---|---|---|
| iOS Shortcut | v1 | Primary trigger. Paste JD, optional questions, run. |
| curl | v1 | For testing and laptop use. |
| Web UI (single page) | v2 | Paste JD, see live status, preview PDF in browser. |
| Chrome extension | v3 | Right-click on a JD page, generate. |
| LinkedIn scraping | never | ToS issues, brittle, paste is fine. |

## Out of scope, deliberately

- **Multi-tenancy.** This is a personal tool. Anyone else who wants something similar should fork and adapt.
- **Resume score dashboards / analytics UI.** The `/jobs/{job_id}` view is enough.
- **Generating multiple variant resumes per JD.** Pick one. Variants is how this turns into iteration loop hell.
- **Real-time collaborative editing of the corpus.** Edit in Obsidian, push, reindex.
- **A "rewrite this bullet" interactive endpoint.** Tweak the `.tex` yourself if you want a one-off change. The corpus is the place for changes that should persist.
