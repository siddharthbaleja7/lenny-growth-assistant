# agent-transcripts/

This folder holds raw Claude Code (or other coding-agent) session logs for this project,
per the take-home's deliverable #6 (see ASSIGNMENT_SOURCE.md / PROJECT_BRIEF.md section 4).

## What goes here
- Exported session transcripts covering the actual build of this project — including
  planning, scaffolding, debugging, and any dead ends.
- At minimum one transcript that shows a **real failure and correction** (a broken migration,
  a bad retrieval config, a wrong assumption that got fixed) — clean happy-path-only logs are
  not sufficient for this deliverable.

## Before committing
- Grep every transcript for API keys, tokens, and credentials and redact them
  (e.g. `ANTHROPIC_API_KEY`, database passwords, any pasted `.env` contents).
- Confirm no customer/user data or unrelated personal information is present.

## Suggested naming
`YYYY-MM-DD-short-topic.md` (or `.jsonl` if exporting raw session data).

## What's actually here

- [`2026-08-26-phase5-followup-retrieval-bug.md`](2026-08-26-phase5-followup-retrieval-bug.md) —
  a follow-up request ("make an HTML one-pager summarizing this") silently lost all grounding
  because retrieval only ever embedded the current message, never prior context. Found via a
  real Playwright round trip, not code review; root-caused from backend logs; fixed and
  re-verified.
- [`2026-08-26-phase6-hf-cache-dns-bug.md`](2026-08-26-phase6-hf-cache-dns-bug.md) — a routine
  test run took 112s and failed on a `huggingface.co` DNS error. Root cause: the embedding
  model's cache lived in the container's writable layer, not a volume, so every container
  recreation (many, across this session's provider-switching) silently forced a re-download.
  Fixed with a persistent `hf_cache` volume; verified via the timing difference across a forced
  recreation (6.49s vs. a fresh download), not just "no error this time."
- [`2026-08-26-phase6-resilience-verification.md`](2026-08-26-phase6-resilience-verification.md)
  — real screenshots + DOM evidence for the Ollama-down / Postgres-down / recovery flow, driven
  live through the actual UI. Includes a real methodology bug found mid-verification (macOS's
  Ollama.app respawns a killed server process in ~2s, so a naive `pkill` can't produce an
  observable outage) and how it was corrected before re-verifying.
