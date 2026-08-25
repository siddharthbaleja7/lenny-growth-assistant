# architecture.md — The Lenny Growth Assistant

## 1. Component boundaries

```
┌─────────────────────┐        HTTP         ┌──────────────────────────┐
│  Frontend (React)    │ ──────────────────► │  FastAPI backend         │
│  - Chat pane          │ ◄────────────────── │  - routers (health/      │
│  - Artifact Viewer    │   (sync JSON, not   │    sessions/artifacts)   │
│    (iframe/markdown)  │    SSE — see §3)    │  - Agent layer (qa /     │
└─────────────────────┘                      │    ship30_essay /        │
                                               │    artifact_gen skills) │
                                               │  - ModelProvider         │
                                               │    (Anthropic|Ollama|   │
                                               │     Groq — see §6)      │
                                               │  - Retrieval service     │
                                               └───────────┬──────────────┘
                                                            │
                                    ┌───────────────────────┼───────────────────┐
                                    ▼                        ▼                   ▼
                          ┌──────────────────┐   ┌───────────────────┐  ┌──────────────┐
                          │ PostgreSQL 16     │   │ Ollama (host)      │  │ Anthropic /   │
                          │ + pgvector        │   │ llama3.2:3b        │  │ Groq API      │
                          │ sessions/messages/│   └───────────────────┘  │ (cloud)       │
                          │ transcript_chunks/│                          └──────────────┘
                          │ sources_cited/    │
                          │ artifacts         │
                          └──────────────────┘
```

Boundaries:
- **Frontend** never talks to Postgres, Ollama, or Anthropic/Groq directly — only to the FastAPI backend.
- **Retrieval service** (`backend/app/services/retrieval.py`) is a standalone module (embedding + pgvector query) that the agent layer calls as a plain Python function; it has no knowledge of which model provider is active.
- **ModelProvider** is the only place that knows how to talk to Anthropic/Ollama/Groq; the agent layer and routers depend only on its interface.
- **Ingestion pipeline** (`scripts/ingest.py`) runs independently of the running app — it populates pgvector and does not run inside the request path.
- **Deviation from the original plan:** the agent layer does not use the literal `claude-agent-sdk` package (Anthropic's autonomous-coding-harness SDK) — that package's tool-calling loop is built for a different shape of problem (an agent driving a computer/repo) than this project's retrieve-then-generate RAG flow. The agent layer is built on the plain `anthropic` Python SDK's Messages API instead (already the dependency committed in `backend/requirements.txt` since Phase 1), used to implement our own routing/retrieval/generation flow. This is a scope interpretation made early and never revisited, not a silent substitution — flagged here for anyone comparing against the assignment's "Anthropic Claude Agent SDK" wording literally.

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
    provider_used   TEXT,                      -- 'anthropic' | 'ollama' | 'groq', null for user messages
    model_name      TEXT,                       -- e.g. 'claude-sonnet-5', 'llama3.2:3b', 'openai/gpt-oss-120b'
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
{ "error": { "code": "PROVIDER_UNAVAILABLE", "message": "...", "detail": null } }
```
Real codes in use: `SESSION_NOT_FOUND`, `ARTIFACT_NOT_FOUND` (404), `VALIDATION_ERROR` (422),
`DB_UNAVAILABLE`, `MISSING_API_KEY`, `PROVIDER_UNAVAILABLE` (503), `MODEL_TIMEOUT` (504),
`PROVIDER_ERROR` (502), `MODEL_NOT_FOUND` (503), `UNKNOWN_PROVIDER` (500).

**Deviation from the original plan, in two places:**
1. **No separate `/essay` or `/artifacts` POST endpoints.** The original design called for dedicated endpoints per skill; the actual implementation routes all three skills (Q&A, essay, artifact generation) through the single `POST /sessions/{id}/messages` endpoint via `router.py`'s intent classifier (see §5) — simpler for the frontend (one call site) and keeps routing decisions server-side and inspectable via the response's `intent` field, rather than requiring the client to pre-decide which endpoint to call.
2. **No SSE streaming.** `POST /sessions/{id}/messages` returns a single synchronous JSON response once generation completes, not a token stream. This was a deliberate scope cut made early (Phase 3) to ship the core grounding/citation loop first — perceived latency is mitigated client-side with a "thinking" indicator (see design.md §3) instead. Streaming remains a documented gap, not a silent omission.

| Method | Path | Request | Response |
|---|---|---|---|
| `GET` | `/health` | — | `{ "status": "ok", "db": "ok", "provider": "ollama", "ollama_reachable": true }` — `ollama_reachable` is always checked (pings Ollama's `/api/tags`), regardless of which provider is currently active, so an evaluator can see local-model availability even when running on a cloud provider. |
| `POST` | `/sessions` | `{ "client_label"?: string }` | `{ "session_id": uuid, "created_at": iso8601, "updated_at": iso8601, "client_label": string\|null, "model_provider": string }` |
| `GET` | `/sessions` | — | `{ "sessions": [{ "session_id": uuid, "created_at": iso8601, "updated_at": iso8601, "client_label": string\|null, "model_provider": string }, ...] }` — sorted by `updated_at desc`, backs the sidebar session list in design.md |
| `GET` | `/sessions/{id}` | — | `{ "session_id": uuid, "model_provider": string, "messages": [{ "id": uuid, "role": string, "content": string, "provider_used": string\|null, "model_name": string\|null, "created_at": iso8601, "artifact_id": uuid\|null }, ...] }` — each message's `artifact_id` links back to that message's generated artifact if any, added in Phase 6 so resuming a session restores its Artifact Viewer state, not just the chat transcript (previously this was `null` on every message; the frontend had no way to know which past message had produced an artifact). |
| `POST` | `/sessions/{id}/messages` | `{ "content": string }` (1-4000 chars) | `{ "message_id": uuid, "content": string, "provider_used": string\|null, "model_name": string\|null, "latency_ms": int, "intent": "answer_question"\|"write_essay"\|"generate_artifact", "sources": [{ "episode_title": string, "guest_name": string\|null, "chunk_id": uuid, "relevance_score": float }, ...], "artifact_id": uuid\|null }` |
| `GET` | `/artifacts/{id}` | — | `{ "artifact_id": uuid, "type": "markdown"\|"html", "title": string\|null, "content": string, "created_at": iso8601 }` |

Validation: Pydantic v2 schemas reject empty/overlong `content` (1-4000 chars) with a `422 VALIDATION_ERROR`, not `400` — matches FastAPI/Pydantic's default status code for request validation failures, and this project's global exception handler reformats FastAPI's default validation error body into the same `{ "error": {...} }` shape as every other error.

## 4. Ingestion → chunking → embedding → retrieval flow

1. **Fetch** (`scripts/fetch_transcripts.sh`): clones/pulls `ChatPRD/lennys-podcast-transcripts` into `data/raw/` (gitignored). A committed `data/sample/` (3-5 transcripts) lets the repo run out-of-the-box without this step.
2. **Chunk** (`scripts/ingest.py`): each transcript Markdown file is split into speaker turns, then greedily re-grouped into chunks up to 800 "tokens" (word-count-based estimate, not a real tokenizer — sufficient for similarity search) with a ~100-token overlap carried from the tail of one chunk into the next, capped so a single oversized turn or overlap slice can never push a chunk far past the 800 target (an earlier version allowed exactly that — see the "chunker bug" note below). Episode title and guest name are parsed from each file's YAML frontmatter (not the filename).
3. **Embed**: each chunk is embedded locally via `sentence-transformers/all-MiniLM-L6-v2` (384-dim), batched for throughput. No external API call — keeps ingestion free and offline-capable.
4. **Index**: embeddings inserted into `transcript_chunks.embedding` (pgvector column), with an HNSW cosine-similarity index built after bulk load.
5. **Retrieve** (runtime, per user query): the embedding query is built by `retrieval.py`'s `build_retrieval_query()` — the current message alone if it's the first turn, otherwise the current message prefixed with the most recent prior user turn. This exists because a topic-referencing follow-up ("turn this into an essay", "make an HTML one-pager summarizing this") carries no topical content on its own — found via testing when exactly that phrasing retrieved zero chunks and silently fell through to "not enough information" despite a perfectly answerable prior context. The resulting query is embedded with the same model, top-k (default k=6, or k*2 for the essay skill — see section 5a) chunks are fetched via cosine similarity, filtered by a minimum similarity threshold. If zero chunks clear the threshold, retrieval returns empty and the agent layer emits the "not enough information" response instead of calling the LLM with no grounding.
6. **Trace-back**: each chunk retains `source_file` + `chunk_index`, so every citation shown to the user maps back to an exact transcript location — this is what populates `sources_cited`.
7. **Refresh**: re-running `scripts/ingest.py` is idempotent (upserts by `source_file` + `chunk_index`), so refreshing the corpus is a manual re-run, not a live pipeline (per PRD assumption #4).

**Chunker bug (found and fixed during Phase 2 testing):** the first version's flush condition
gated the "would this exceed the max size" check behind "is the buffer already at least the min
size" — meaning a small buffer could silently absorb one oversized turn far past the 800-token
target before the next check finally caught it. Separately, its overlap logic could carry an
entire oversized turn forward as "overlap" instead of a small slice, compounding the problem.
Measured effect: chunks up to 1568 estimated tokens (2x target) before the fix; capped at ~880
(a single small, expected overshoot) after. Caught by directly inspecting chunk word-count
distributions post-ingest, not by assuming the code was correct because it ran without errors.

## 5. Agent routing

The agent layer (built on the plain `anthropic` Python SDK's Messages API — see §1's deviation note, not the `claude-agent-sdk` package) exposes three capabilities, routed by intent classification on the incoming message rather than free-form prompting:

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

1. `.env` sets `MODEL_PROVIDER=anthropic|ollama|groq`, plus provider-specific config (`ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `GROQ_API_KEY`, `GROQ_MODEL`). `groq` is a temporary interim dev/testing provider, not part of the fixed provider set — see PRD.md assumption #5.
2. On backend startup, a factory (`get_model_provider()` in `backend/app/agent/providers.py`) reads `MODEL_PROVIDER` and constructs the matching `ModelProvider` implementation (`AnthropicProvider`, `OllamaProvider`, or `GroqProvider`), all satisfying the same interface: `generate(messages, system_prompt, tools=None, max_tokens=DEFAULT_MAX_TOKENS) -> str`. This returns the full generated text synchronously, not a stream — see §3's streaming note.
3. All call sites (`qa.py`, `ship30_essay.py`, `artifact_gen.py`) depend only on the `ModelProvider` interface — no branching on provider name outside the factory.
4. `/health` surfaces the active provider to the frontend (there is no separate `/config` endpoint — that was never built; `/health` covers this need), which renders it as a persistent badge near the chat input.
5. **Fallback behavior**: if `MODEL_PROVIDER=ollama` and Ollama is unreachable (connection refused, model not pulled), `/health` reports `ollama_reachable: false` (checked unconditionally, regardless of the active provider) and message requests return a structured `503 { "error": { "code": "PROVIDER_UNAVAILABLE" } }` rather than hanging — the frontend surfaces this as an explicit banner instructing the user to start Ollama / pull the model. There is no automatic silent fallback between providers: that would spend cloud budget or produce quality changes the user didn't ask for, so the toggle is explicit-only, per PRD scope. Verified for real (not just unit-tested) via Playwright in Phase 6: killing Ollama mid-session produces a visible, readable error banner and the composer re-enables itself; restarting Ollama and sending a follow-up recovers the same session without a reload.
6. `max_tokens` matters per call site: the default (1500) suits a Q&A answer; the essay skill explicitly requests 3000 — found necessary after a first essay attempt was silently truncated mid-sentence with no ending or takeaway at the default.

## 7. Artifact security / sandboxing

- **HTML artifacts** render inside an `<iframe>` with `sandbox="allow-scripts"` only — explicitly no `allow-same-origin`, no `allow-forms`, no `allow-popups`. This means any script in the artifact runs in an opaque origin: it cannot read/write the parent page's DOM, cookies, or localStorage, and (combined with a strict `Content-Security-Policy` meta tag injected into the artifact's own HTML: `default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'`) cannot make network requests, load external resources, or navigate the top-level page.
- **Markdown artifacts** render via `react-markdown` with `rehype-sanitize`, which strips raw HTML tags/attributes not on an explicit allowlist (headings, lists, emphasis, code blocks, tables, links with safe schemes only). Raw HTML embedded in Markdown is never passed to `dangerouslySetInnerHTML`.
- Artifacts are stored as plain text in Postgres (`artifacts.content`) — no server-side HTML execution ever occurs; rendering is entirely client-side and sandboxed.
- This is documented for evaluators as: *the viewer permits* visual rendering and inline scripting confined to the iframe's opaque origin; *it blocks* any cross-origin access to the app, any network egress from within the artifact, and any raw HTML in Markdown output.

## 8. Deployment topology

- **Local (evaluation target)**: `docker-compose.yml` runs three services — `postgres` (pgvector image), the FastAPI `backend`, and the Vite dev server `frontend` (no static-build/production-server path was built; dev server is used directly, matching this project's local-evaluation scope) — all reachable on documented localhost ports. **Ollama runs on the host**, not in Docker, since GPU/Metal acceleration doesn't reliably pass through to containers on most evaluator machines (documented explicitly in README as a deliberate deviation from "everything in Compose").
- **One-command startup**: `docker compose up -d` brings up Postgres + backend + frontend; a documented separate step (`ollama serve` + `ollama pull llama3.2:3b`) covers the local model, since it's outside Compose's reach. `backend`/`frontend` are bind-mounted with hot-reload (uvicorn `--reload`, Vite HMR), so a rebuild is only needed when `requirements.txt`/`package.json` change, not for routine code edits.
- **Persistent volumes**: `pgdata` (Postgres data) and `hf_cache` (the downloaded embedding model, `/root/.cache/huggingface` in the backend container). The `hf_cache` volume was added in Phase 6 after a real failure: without it, every backend container recreation re-downloaded `all-MiniLM-L6-v2` from huggingface.co, and one such recreation hit a transient DNS failure mid-download, failing an otherwise-unrelated test run. The embedding pipeline is meant to be offline-capable after first use (see §4); the missing volume was silently undermining that.
- **Environment config**: single `.env` file (from `.env.example`) read by both Docker Compose (DB credentials) and the backend (provider config, ports).
- **Production note (out of scope but documented)**: a real rollout would move Postgres to a managed instance (Supabase/Railway, as the brief allows), run Ollama on a GPU-backed host or drop local-model support entirely for a hosted deployment, add auth in front of the API, and replace the dev-server frontend with a built static bundle behind a real web server — called out explicitly rather than silently assumed.
