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
`YYYY-MM-DD-short-topic.md` (or `.jsonl` if exporting raw session data), e.g.:
- `2026-08-25-project-scaffold.md`
- `2026-08-26-ingestion-pipeline-debug.md`
