# architecture.md — The Lenny Growth Assistant

## 1. Component boundaries

```
┌─────────────────────┐      HTTP/SSE       ┌──────────────────────────┐
│  Frontend (React)    │ ──────────────────► │  FastAPI backend         │
│  - Chat pane          │ ◄────────────────── │  - routers (chat/session/│
│  - Artifact Viewer    │                      │    artifact/health)     │
│    (iframe/markdown)  │                      │  - Agent layer (Claude  │
└─────────────────────┘                      │    Agent SDK)            │
                                               │  - ModelProvider         │
                                               │    (Anthropic|Ollama)    │
                                               │  - Retrieval service     │
                                               └───────────┬──────────────┘
                                                            │
                                    ┌───────────────────────┼───────────────────┐
                                    ▼                        ▼                   ▼
                          ┌──────────────────┐   ┌───────────────────┐  ┌──────────────┐
                          │ PostgreSQL 16     │   │ Ollama (host)      │  │ Anthropic API │
                          │ + pgvector        │   │ llama3.1:8b        │  │ (cloud)       │
                          │ sessions/messages/│   └───────────────────┘  └──────────────┘
                          │ sources/artifacts │
                          └──────────────────┘
```

Boundaries:
- **Frontend** never talks to Postgres, Ollama, or Anthropic directly — only to the FastAPI backend.
- **Retrieval service** is a standalone module (embedding + pgvector query) that the agent layer calls as a tool; it has no knowledge of which model provider is active.
- **ModelProvider** is the only place that knows how to talk to Anthropic vs. Ollama; the agent layer and routers depend only on its interface.
- **Ingestion pipeline** (`scripts/ingest.py`) runs independently of the running app — it populates pgvector and does not run inside the request path.

## 2. Database schema (PostgreSQL 16 + pgvector)

```sql
-- sessions: one row per chat session
CREATE TABLE sessions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    client_label    TEXT,                     -- optional user-supplied display name
    model_provider  TEXT NOT NULL DEFAULT 'anthropic'  -- provider active when session started
);

-- messages: one row per chat turn (user or assistant)
CREATE TABLE messages (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    role            TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content         TEXT NOT NULL,
    provider_used   TEXT,                      -- 'anthropic' | 'ollama', null for user messages
    model_name      TEXT,                       -- e.g. 'claude-sonnet-5', 'llama3.1:8b'
    latency_ms      INTEGER,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- transcript_chunks: ingested + embedded corpus (populated by ingestion script, not by chat traffic)
CREATE TABLE transcript_chunks (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    episode_title   TEXT NOT NULL,
    guest_name      TEXT,
    source_file     TEXT NOT NULL,             -- path within the corpus
    chunk_index     INTEGER NOT NULL,           -- ordering within source file
    content         TEXT NOT NULL,
    embedding       VECTOR(384) NOT NULL,       -- all-MiniLM-L6-v2 dimensionality
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX ON transcript_chunks USING hnsw (embedding vector_cosine_ops);

-- sources_cited: transcript chunks referenced by a given assistant message
CREATE TABLE sources_cited (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    message_id      UUID NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
    episode_title   TEXT NOT NULL,
    guest_name      TEXT,
    chunk_id        UUID NOT NULL REFERENCES transcript_chunks(id),
    relevance_score FLOAT NOT NULL
);

-- artifacts: generated Markdown/HTML documents
CREATE TABLE artifacts (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id      UUID NOT NULL REFERENCES sessions(id) ON DELETE CASCADE,
    message_id      UUID REFERENCES messages(id) ON DELETE SET NULL,
    type            TEXT NOT NULL CHECK (type IN ('markdown', 'html')),
    title           TEXT,
    content         TEXT NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ON messages (session_id);
CREATE INDEX ON sources_cited (message_id);
CREATE INDEX ON artifacts (session_id);
```

**Relationships:** `sessions 1—N messages`, `messages 1—N sources_cited`, `sources_cited N—1 transcript_chunks`, `sessions 1—N artifacts` (with optional link to the triggering `message`).

## 3. API endpoints

All request/response bodies are Pydantic v2 models; errors follow a consistent shape:
```json
{ "error": { "code": "RETRIEVAL_EMPTY", "message": "...", "detail": null } }
```

| Method | Path | Request | Response |
|---|---|---|---|
| `GET` | `/health` | — | `{ "status": "ok", "db": "ok", "provider": "anthropic", "ollama_reachable": true }` |
| `POST` | `/sessions` | `{ "client_label"?: string }` | `{ "session_id": uuid, "created_at": iso8601, "model_provider": string }` |
| `GET` | `/sessions` | — | `{ "sessions": [{ "session_id": uuid, "created_at": iso8601, "updated_at": iso8601, "client_label": string\|null, "model_provider": string }, ...] }` — sorted by `updated_at desc`, backs the sidebar session list in design.md |
| `GET` | `/sessions/{id}` | — | `{ "session_id": uuid, "messages": [...], "model_provider": string }` |
| `POST` | `/sessions/{id}/messages` | `{ "content": string }` | SSE stream of `{ "delta": string }` events, terminating with `{ "message_id": uuid, "sources": [...], "provider_used": string }` |
| `POST` | `/sessions/{id}/essay` | `{ "topic"?: string }` | Same streaming shape as messages, plus `{ "artifact_id": uuid, "type": "markdown" }` |
| `POST` | `/sessions/{id}/artifacts` | `{ "instruction": string, "type": "markdown"\|"html" }` | `{ "artifact_id": uuid, "type": string, "content": string }` |
| `GET` | `/artifacts/{id}` | — | `{ "artifact_id": uuid, "type": string, "content": string, "created_at": iso8601 }` |
| `GET` | `/config` | — | `{ "model_provider": string, "model_name": string }` — surfaced to the frontend for the "active provider" indicator |

Validation: Pydantic v2 schemas reject empty `content`, enforce `type` enum on artifact requests, and cap message length (e.g. 4000 chars) with a `400` structured error. Health endpoint checks DB connectivity and, if `MODEL_PROVIDER=ollama`, pings the Ollama `/api/tags` endpoint.

## 4. Ingestion → chunking → embedding → retrieval flow

1. **Fetch** (`scripts/fetch_transcripts.sh`): clones/pulls `ChatPRD/lennys-podcast-transcripts` into `data/raw/` (gitignored). A committed `data/sample/` (3-5 transcripts) lets the repo run out-of-the-box without this step.
2. **Chunk** (`scripts/ingest.py`): each transcript Markdown file is split by speaker turn where possible, then re-grouped into ~500-token chunks with ~50-token overlap, preserving episode title and guest name as chunk metadata (parsed from filename/frontmatter).
3. **Embed**: each chunk is embedded locally via `sentence-transformers/all-MiniLM-L6-v2` (384-dim), batched for throughput. No external API call — keeps ingestion free and offline-capable.
4. **Index**: embeddings inserted into `transcript_chunks.embedding` (pgvector column), with an HNSW cosine-similarity index built after bulk load.
5. **Retrieve** (runtime, per user query): the embedding query is built by `retrieval.py`'s `build_retrieval_query()` — the current message alone if it's the first turn, otherwise the current message prefixed with the most recent prior user turn. This exists because a topic-referencing follow-up ("turn this into an essay", "make an HTML one-pager summarizing this") carries no topical content on its own — found via testing when exactly that phrasing retrieved zero chunks and silently fell through to "not enough information" despite a perfectly answerable prior context. The resulting query is embedded with the same model, top-k (default k=6, or k*2 for the essay skill — see section 5a) chunks are fetched via cosine similarity, filtered by a minimum similarity threshold. If zero chunks clear the threshold, retrieval returns empty and the agent layer emits the "not enough information" response instead of calling the LLM with no grounding.
6. **Trace-back**: each chunk retains `source_file` + `chunk_index`, so every citation shown to the user maps back to an exact transcript location — this is what populates `sources_cited`.
7. **Refresh**: re-running `scripts/ingest.py` is idempotent (upserts by `source_file` + `chunk_index`), so refreshing the corpus is a manual re-run, not a live pipeline (per PRD assumption #4).

## 5. Agent routing

The agent layer (Anthropic Claude Agent SDK) exposes three capabilities, routed by intent classification on the incoming message rather than free-form prompting:

- **`answer_question`** (default) — retrieval tool call → grounded answer with citations.
- **`write_essay`** — the Ship 30/30 skill: takes the current session's grounded context (or a specified topic), re-retrieves as needed, and generates the structured essay per the skill's encoded rules (word count, hook, headings, takeaway).
- **`generate_artifact`** — takes the conversation context and an explicit type (markdown/html), produces a self-contained document.

Routing logic (as implemented in `backend/app/agent/router.py`): a rule-based keyword classifier — deliberately not an LLM call — inspects the user message for explicit intent signals ("write this as an essay," "make this an HTML page," "turn this into a doc") and dispatches to the matching tool/skill, returning which exact keyword matched alongside the intent so a routing decision is always inspectable, not opaque; absent a match, it defaults to `answer_question`. This keeps routing latency-cheap and provider-independent (a keyword match costs nothing extra even when `MODEL_PROVIDER=ollama`), at the cost of missing phrasing outside the keyword lists — an explicit, accepted trade-off (see the module's own comments). Each skill is implemented as its own module with its own system prompt and constraints — not a single overloaded prompt — so routing failures are attributable to a specific step during debugging.

### 5a. Ship 30/30 essay skill — named principles

`backend/app/agent/skills/ship30_essay.py` builds its system prompt from five separately-named
principle blocks (not one prompt blob), each traceable to a specific source so the skill's
behavior can be debugged principle-by-principle rather than as an opaque whole:

| Principle | Source | What it constrains |
|---|---|---|
| `HOOK_PRINCIPLE` | Ship 30/30's 5-element headline framework ("How to Write An Atomic Essay," ship30for30.com) | Opening must be ONE short prose line (not a formatted title/heading) that implies audience, topic, emotional register, promised outcome, and scope through what it says. |
| `STRUCTURE_PRINCIPLE` | Ship 30/30's essay skeleton + the ABCDE narrative arc (Action/Background/Development/Climax/Ending, from Anne Lamott's *Bird by Bird*, as referenced in "How To Write A Punchy Personal Story," ship30for30.com) | Narrative prose, not a structured explainer — explicitly forbids numbered section headers and Markdown tables; momentum comes from paragraphs setting up the next paragraph, shaped by the ABCDE arc. |
| `SKIMMABILITY_PRINCIPLE` | Same atomic-essay guide | Skimmability via short paragraphs (2-4 sentences) and one bolded phrase per paragraph — explicitly not via headers or tables, since those pulled the model toward a listicle/wiki shape in testing (see below). |
| `TAKEAWAY_PRINCIPLE` | The Ending step of ABCDE, made explicit per PRD.md's "specific, useful takeaway" acceptance criterion | Essay must close on one concrete, actionable takeaway delivered as prose — not a platitude, not a labeled "Takeaway:" heading. |
| `GROUNDING_PRINCIPLE` | This project's own citation requirement (PRD.md Flow B/D), mirroring `qa.py`'s explicit citation format | Overrides the style principles above where they'd conflict — every claim must cite the real guest/episode name from its `[Source: ...]` CONTEXT tag; a generic `(source)` placeholder is explicitly disallowed. First mention of a source uses the full `(Guest Name, "Episode Title")` form; subsequent claims from the same source use a short natural-language attribution ("Dan explains...", "he argues...") instead of repeating the full parenthetical verbatim — an earlier version required the full form on every claim and produced the same 15-word parenthetical 13 times in one essay. **Guest-only attribution**: chunk `content` interleaves both the guest's and the podcast host's turns (chunking groups consecutive speaker turns regardless of who's speaking — see section 4), but only `guest_name` is a structured, queryable column; there is no host field anywhere in the schema. The prompt now explicitly forbids naming the host as the source of a claim, even when the host's own turn literally contains that claim in the raw text — otherwise the essay can attribute a point to someone the citation system (`sources_cited`, `format_sources_section()`) has no way to represent or verify. |

**Revision note:** the first version of this prompt asked for "descriptive headings" (skimmability) and "outline key points" (structure) without forbidding tables or numbered sections, and asked for grounding without specifying a citation format. In testing this produced a numbered wiki-style explainer with three Markdown tables and literal `(source)` placeholders instead of real citations — technically grounded, but not an atomic essay and not actually citing anything. The table above reflects the corrected, tightened version.

Note on `ASSIGNMENT_SOURCE.md`'s second linked resource, "Impeccable": on inspection it is a
frontend/UI design-vocabulary tool for AI coding agents (`impeccable.style`), unrelated to essay
writing — not used here. It's relevant instead to the frontend/artifact-viewer design work.

The skill reuses `retrieval.py`'s `retrieve()`/`format_sources_section()` unchanged from the
Q&A path (section 4/6 below) — only the prompt and word-count shaping are essay-specific. It
retrieves with `top_k * 2` (more source material than a direct answer needs, to sustain ~1,250
words of grounded narrative) and, on success, persists its output as an `artifacts` row
(`type='markdown'`) linked to the triggering assistant message — see section 2's schema.

## 6. Model toggle — end to end

1. `.env` sets `MODEL_PROVIDER=anthropic|ollama`, plus provider-specific config (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`).
2. On backend startup, a factory reads `MODEL_PROVIDER` and constructs the matching `ModelProvider` implementation (`AnthropicProvider` or `OllamaProvider`), both satisfying the same interface (`generate(messages, tools) -> stream`).
3. All call sites (agent layer, essay skill, artifact skill) depend only on the `ModelProvider` interface — no branching on provider name outside the factory.
4. `/config` and `/health` surface the active provider/model to the frontend, which renders it as a persistent badge near the chat input.
5. **Fallback behavior**: if `MODEL_PROVIDER=ollama` and Ollama is unreachable (connection refused, model not pulled), `/health` reports `ollama_reachable: false` and message requests return a structured `503 { "error": { "code": "PROVIDER_UNAVAILABLE" } }` rather than hanging — the frontend surfaces this as an explicit banner instructing the user to start Ollama / pull the model. There is no automatic silent fallback from Ollama to Anthropic (or vice versa): that would spend cloud budget or produce quality changes the user didn't ask for, so the toggle is explicit-only, per PRD scope.

## 7. Artifact security / sandboxing

- **HTML artifacts** render inside an `<iframe>` with `sandbox="allow-scripts"` only — explicitly no `allow-same-origin`, no `allow-forms`, no `allow-popups`. This means any script in the artifact runs in an opaque origin: it cannot read/write the parent page's DOM, cookies, or localStorage, and (combined with a strict `Content-Security-Policy` meta tag injected into the artifact's own HTML: `default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'`) cannot make network requests, load external resources, or navigate the top-level page.
- **Markdown artifacts** render via `react-markdown` with `rehype-sanitize`, which strips raw HTML tags/attributes not on an explicit allowlist (headings, lists, emphasis, code blocks, tables, links with safe schemes only). Raw HTML embedded in Markdown is never passed to `dangerouslySetInnerHTML`.
- Artifacts are stored as plain text in Postgres (`artifacts.content`) — no server-side HTML execution ever occurs; rendering is entirely client-side and sandboxed.
- This is documented for evaluators as: *the viewer permits* visual rendering and inline scripting confined to the iframe's opaque origin; *it blocks* any cross-origin access to the app, any network egress from within the artifact, and any raw HTML in Markdown output.

## 8. Deployment topology

- **Local (evaluation target)**: `docker-compose.yml` runs `postgres` (with pgvector image) and the FastAPI `backend` container; the React frontend runs via Vite dev server (or a static build served by a lightweight container) — both reachable on documented localhost ports. **Ollama runs on the host**, not in Docker, since GPU/Metal acceleration doesn't reliably pass through to containers on most evaluator machines (documented explicitly in README as a deliberate deviation from "everything in Compose").
- **One-command startup**: `docker compose up` brings up Postgres + backend + frontend; a documented separate step (`ollama serve` + `ollama pull llama3.1:8b`) covers the local model, since it's outside Compose's reach.
- **Environment config**: single `.env` file (from `.env.example`) read by both Docker Compose (DB credentials) and the backend (provider config, ports).
- **Production note (out of scope but documented)**: a real rollout would move Postgres to a managed instance (Supabase/Railway, as the brief allows), run Ollama on a GPU-backed host or drop local-model support entirely for a hosted deployment, and add auth in front of the API — called out explicitly rather than silently assumed.
