# The Lenny Growth Assistant — Master Project Brief

This file is permanent context for Claude Code. Keep it in the repo root and reference it
at the start of every session ("read PROJECT_BRIEF.md first"). It encodes decisions so you
don't re-litigate them every session and so the final submission is internally consistent.

## 0. What we're building (one paragraph)
A full-stack conversational web app that answers product/growth questions strictly from
Lenny's Podcast transcripts (RAG, cited sources), can turn a grounded answer into a
Ship 30 for 30–style essay via a dedicated skill, and can generate Markdown/HTML artifacts
rendered in an in-app Artifact Viewer next to the chat. Backend: FastAPI + PostgreSQL.
Agent layer: Anthropic Claude Agent SDK. Model layer is swappable between a cloud provider
(Anthropic) and a local model via Ollama, controlled by config, no code changes.

## 1. Fixed technical decisions (don't re-decide these mid-project)
- Backend: FastAPI, Python 3.11+, SQLAlchemy + Alembic for migrations, Pydantic v2 for schemas.
- DB: PostgreSQL 16 via Docker Compose. Use `pgvector` extension for embeddings — one database,
  no separate vector store, simpler ops story for the evaluator.
- Agent layer: Anthropic Claude Agent SDK (Python). Model selection is injected via a
  `ModelProvider` interface with two implementations: `AnthropicProvider` and `OllamaProvider`,
  chosen by a `MODEL_PROVIDER` env var. This is the "flexible LLM configuration" requirement —
  build it as a strategy pattern, not an if/else scattered through the code.
- Local model: Ollama running `llama3.2:3b` (~2GB). Originally planned as `llama3.1:8b` per this
  line's earlier text; switched during Phase 3 after measuring 60-90+ second responses on the
  8GB RAM dev machine (memory pressure from the 8b model's ~5.7GB footprint alongside Docker
  Desktop, not a code defect) — a 7B-class fallback (e.g. `qwen2.5:7b`) would remain in the same
  danger zone on 8GB, so a 3B-class model was chosen instead. Documented with the full trade-off
  (weaker citation/formatting precision, less reliable abstention behavior) in README.md and
  PRD.md's risk table. On a machine with more RAM headroom (16GB+), swap back to an 8b-class
  model via `OLLAMA_MODEL` in `.env` for better quality.
- Embeddings: use a local/free embedding approach for the knowledge base so the pipeline
  doesn't hard-depend on a paid API — sentence-transformers (`all-MiniLM-L6-v2`) run locally,
  stored in pgvector. Cite this as a cost/latency trade-off in the PRD.
- Frontend: React + Vite + TypeScript, Tailwind. Two-pane layout: chat on the left, Artifact
  Viewer on the right (collapsible on mobile). This mirrors Claude.ai's own artifact UX —
  useful precedent to point to in design.md.
- Artifact rendering security: render HTML artifacts inside a **sandboxed iframe**
  (`sandbox="allow-scripts"` only, no `allow-same-origin`, strict CSP inside the iframe,
  no network egress from the artifact). Markdown artifacts render via a sanitizing markdown
  renderer (e.g. `react-markdown` + `rehype-sanitize`), never `dangerouslySetInnerHTML` raw.
  Document this explicitly in a "Security" section of architecture.md — it's a named
  requirement in the brief and evaluators will look for it specifically.
- Sessions/persistence: `sessions`, `messages`, `sources_cited`, `artifacts` tables in Postgres.
  Session id = UUID, returned to frontend, stored client-side to resume conversations.
- Data source: clone the public transcript corpus from GitHub — `ChatPRD/lennys-podcast-transcripts`
  (269 episodes, clean per-guest Markdown files, MIT-style community reuse for research/education)
  as a git submodule or a one-time `scripts/fetch_transcripts.sh` download step. Do NOT commit
  the transcripts into your own repo's history if the license is ambiguous — pull them at
  setup time and gitignore the raw corpus; commit only a small sample (3-5 transcripts) so the
  repo works out of the box without a fetch step for evaluators in a hurry.

## 2. Priorities if anything has to give (still build everything — this is fallback ordering only)
1. RAG answers with real citations (this is the core product loop, weighted heaviest in eval)
2. Model toggle actually working (cloud + Ollama both demoably)
3. Artifact viewer rendering both Markdown and HTML safely
4. Ship 30/30 skill producing a real ~1250 word essay grounded in transcripts
5. Docker Compose one-command startup
6. Tests
7. Docs (PRD, design.md, architecture.md, README) — write these as you go, not at the end,
   because architecture.md written after the fact is always vaguer and less trustworthy to a
   reader than one written alongside the code.
8. Observability/structured logging
9. Demo video (manual, last)

## 3. Deliverables checklist (from the brief — track against this literally)
- [ ] Public GitHub repo, sensible structure, no committed secrets
- [ ] README.md — architecture overview, prereqs, install, env vars, local+cloud model setup,
      run commands, tests, troubleshooting
- [ ] PRD.md — user, problem, success metric, assumptions, scope in/out, flows, acceptance
      criteria, risks, implementation plan
- [ ] design.md — UI/UX principles, IA, interaction states, responsive behavior, a11y, decisions
- [ ] architecture.md — DB schema, API endpoints, component boundaries, ingestion/retrieval
      flow, agent routing, model toggle, security, deployment topology
- [ ] agent-transcripts/ — raw Claude Code session logs, including failed attempts and fixes,
      secrets scrubbed
- [ ] tests/ — automated tests for API, retrieval, routing, persistence + manual UI test plan
- [ ] Demo video, 2-3 min, camera on, uploaded to YouTube (unlisted is fine)
- [ ] .env.example with safe defaults, required vs optional vars marked
- [ ] docker-compose.yml — one-command startup

## 4. Session logging requirement (deliverable #6)
Claude Code sessions must be saveable as transcripts. At the start of the project, run
Claude Code with output logging on (or periodically export session history) into
`agent-transcripts/`. Before committing, grep for API keys/tokens and redact. Keep at least
one transcript that shows a real failure + correction (e.g. a broken migration, a bad
retrieval config) — the brief explicitly asks for this, don't just submit clean happy-path logs.
