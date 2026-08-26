# The Lenny Growth Assistant

A full-stack conversational assistant that answers product and growth questions strictly from
Lenny's Podcast transcripts (RAG, cited sources), can turn a grounded answer into a Ship 30 for
30–style essay or a Markdown/HTML artifact rendered safely in-app, and swaps between a cloud and
a local model via one config value. See [PRD.md](PRD.md) for the product spec,
[architecture.md](architecture.md) for system design, and [design.md](design.md) for UI/UX — all
three are kept current against what's actually built, including notes on where the implementation
deviated from the original plan and why.

## Status

Everything in the assignment brief is implemented and working end-to-end, verified live (not
just unit-tested) via a headless browser: grounded Q&A with server-guaranteed citations, the
Ship 30/30 essay skill, Markdown/HTML artifact generation with a sandboxed viewer, the full
two-pane chat+artifact UI, session persistence and resume (including artifact state), the
Anthropic/Ollama/Groq model toggle, and graceful recovery from Ollama and Postgres outages.

Known, documented gaps (not oversights — see the docs linked above for the reasoning):
- No token streaming — responses arrive as a single JSON payload once generation completes.
- The Artifact Viewer shows only the most recent artifact per session, not a multi-artifact tab bar.
- No auth on the API (matches the "internal tool" scope — see PRD.md assumption #10).

## Architecture overview

```
React (Vite dev server, :5173) → FastAPI backend (:8000) → Postgres 16 + pgvector (:5432)
                                        │
                                        ├─→ Ollama (host, :11434) — local model
                                        └─→ Anthropic / Groq API — cloud model
```

- **Backend** (`backend/app/`): FastAPI routers (`health`, `sessions`, `artifacts`) → an agent
  layer of three skills (`qa.py`, `ship30_essay.py`, `artifact_gen.py`) selected by a rule-based
  intent classifier (`router.py`) → a `ModelProvider` interface (`providers.py`) abstracting
  Anthropic/Ollama/Groq → a retrieval service (`services/retrieval.py`) querying pgvector.
- **Ingestion** (`scripts/ingest.py`): offline pipeline, chunks transcripts by speaker turn,
  embeds locally with `sentence-transformers`, writes to `transcript_chunks`. Runs independently
  of the live app.
- **Frontend** (`frontend/src/`): a two-pane React app — sidebar (session list), chat pane
  (messages, composer, provider badge), Artifact Viewer (sandboxed iframe for HTML, sanitized
  Markdown renderer).
- Full endpoint list, DB schema, and every deviation from the original design (with the reasoning
  behind each) are in [architecture.md](architecture.md).

## Prerequisites

- Docker and Docker Compose
- [Ollama](https://ollama.com) installed on your **host** machine (not containerized — see
  architecture.md §8 for why)
- ~4GB free disk space for the backend image (mostly `sentence-transformers`/PyTorch, CPU-only
  build), more if you pull the full transcript corpus
- A machine with at least 8GB RAM will run `llama3.2:3b` (the default); see "Local model setup"
  below if you have more RAM and want better local-model quality

## Install & one-command run

```bash
git clone https://github.com/siddharthbaleja7/lenny-growth-assistant.git && cd lenny-growth-assistant
cp .env.example .env
# edit .env: at minimum confirm MODEL_PROVIDER (ollama needs no API key; anthropic/groq do)

docker compose up -d          # postgres + backend + frontend, one command
ollama serve &                 # if not already running (skip if using anthropic/groq only)
ollama pull llama3.2:3b        # or your chosen model — see "Local model setup" below

curl http://localhost:8000/health   # {"status":"ok","db":"ok","provider":"...","ollama_reachable":true}
```

Then open **http://localhost:5173** in a browser — that's the actual app. The `curl` above just
confirms the backend is healthy; the API examples further down are for scripting/debugging, not
how an evaluator is expected to use this.

### Ingest the transcript corpus

The committed sample corpus (`data/sample/`, 5 transcripts) lets ingestion — and the whole
app — run without any network fetch:

```bash
docker compose exec backend python scripts/ingest.py
```

To use the full 269-episode corpus instead, run `scripts/fetch_transcripts.sh` first (clones
into gitignored `data/raw/`), then re-run `ingest.py` — it automatically prefers `data/raw/`
over `data/sample/` when present. `ingest.py --refresh` re-ingests only files whose content
hash changed since the last run.

## Environment variables

Full list with inline comments in [.env.example](.env.example). Summary:

| Variable | Required? | Purpose |
|---|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | Yes | Local dev Postgres credentials, used by both `docker-compose.yml` and the backend's `DATABASE_URL`. The `lenny`/`lenny` default is a documented local-only placeholder — never used outside this Compose network. |
| `MODEL_PROVIDER` | Yes | `anthropic` \| `ollama` \| `groq`. Selects which `ModelProvider` implementation answers questions — see architecture.md §6. |
| `ANTHROPIC_API_KEY` | Only if `MODEL_PROVIDER=anthropic` | From [console.anthropic.com](https://console.anthropic.com/). |
| `ANTHROPIC_MODEL` | No (default `claude-sonnet-5`) | Only used when `MODEL_PROVIDER=anthropic`. |
| `GROQ_API_KEY` | Only if `MODEL_PROVIDER=groq` | Free tier at [console.groq.com](https://console.groq.com/keys). Groq is a **temporary interim dev option**, not part of the fixed provider set — see PRD.md assumption #5. |
| `GROQ_MODEL` | No (default `openai/gpt-oss-120b`) | Only used when `MODEL_PROVIDER=groq`. Groq's model lineup changes over time — check `GET https://api.groq.com/openai/v1/models` with your key if the default 404s. |
| `OLLAMA_BASE_URL` | No (default `http://host.docker.internal:11434`) | How the backend container reaches Ollama on your host. |
| `OLLAMA_MODEL` | No (default `llama3.2:3b`) | See "Local model setup" below for why this isn't the larger model originally planned. |
| `RETRIEVAL_TOP_K` | No (default `6`) | How many transcript chunks to retrieve per query (the essay skill uses `2×` this). |
| `RETRIEVAL_MIN_SCORE` | No (default `0.35`) | Cosine-similarity floor; below this, retrieval returns empty and the app says "not enough information" instead of guessing. |
| `LOG_LEVEL` | No (default `INFO`) | Structured (JSON) log verbosity. |

Never commit your real `.env` — it's gitignored, and `.env.example` is checked (see
[architecture.md](architecture.md) and this repo's own secret-scan history) to contain no real
values, only placeholders and empty required-key fields.

## Local model setup

**Default: `llama3.2:3b`** (~2GB). This was **not** the original plan — see below if your
machine has more RAM than the dev machine this was built on.

### Why not llama3.1:8b (the originally planned model)?

`llama3.1:8b` (~5.7GB) was the initial choice, matching PROJECT_BRIEF.md's fixed decision. On
the 8GB RAM development machine (Apple M2), running it alongside Docker Desktop caused severe
memory pressure — `ollama ps` showed it correctly using Metal GPU acceleration (not a
missing-acceleration bug), but with almost no RAM headroom left, requests took **60–90+
seconds** due to swapping. This is a hardware ceiling, not a code defect: a 16-token test
prompt alone took 22 seconds (14.2s of that in prompt evaluation).

A `qwen2.5:7b` fallback (PROJECT_BRIEF.md's originally anticipated contingency) would sit in the
same danger zone on 8GB, since it's a similarly-sized model. `llama3.2:3b` (~2GB) leaves real
headroom for Docker Desktop and the rest of the stack, and produced full grounded round-trip
responses reliably during testing — including under live resilience testing (killing/restarting
Ollama mid-session, see Troubleshooting).

**If your machine has 16GB+ RAM**, switch to a larger model for meaningfully better answer
quality (in testing, `llama3.2:3b` sometimes ignored citation-formatting instructions that
larger models followed correctly — see PRD.md's risk table):

```bash
ollama pull llama3.1:8b   # or qwen2.5:7b
```
```
# .env
OLLAMA_MODEL=llama3.1:8b
```

### Known quality trade-off of the smaller model

`llama3.2:3b` is expected to show weaker citation/formatting precision than an 8b-class model,
and possibly less reliable adherence to "say so explicitly when the knowledge base doesn't
support an answer" — smaller models are generally less reliable at following abstention
instructions under prompt pressure. This is documented explicitly (not silently accepted) in
[PRD.md](PRD.md)'s risk table under "Local-model quality vs. cloud." Spot-check this behavior
manually rather than assuming it matches 8b's behavior.

### Ollama connectivity

- `OLLAMA_BASE_URL` defaults to `http://host.docker.internal:11434` so the backend container can
  reach Ollama running on your host.
- `/health` reports `ollama_reachable` regardless of which provider is active, so you can check
  Ollama's status even when running on Anthropic/Groq.
- If Ollama isn't running or the model isn't pulled, requests fail with a structured
  `PROVIDER_UNAVAILABLE` or `MODEL_NOT_FOUND` error (503) — never a raw traceback or an
  indefinite hang. Verified live: killing Ollama mid-session produces a visible error banner in
  the UI and the composer re-enables itself; restarting Ollama recovers the same session.

## Cloud model setup

- **Anthropic** (`MODEL_PROVIDER=anthropic`) — the intended production/eval path. Set
  `ANTHROPIC_API_KEY` in `.env`. No key configured returns a structured `MISSING_API_KEY` error
  (503), not a crash.
- **Groq** (`MODEL_PROVIDER=groq`) — a **temporary interim dev/testing option**, not part of the
  submitted architecture's fixed provider set (see PRD.md assumption #5). Added because no
  Anthropic key was available during development. Set `GROQ_API_KEY` (free tier at
  [console.groq.com](https://console.groq.com/keys)). Free-tier accounts have a per-minute token
  rate limit (8000 TPM at time of writing) — two grounded requests back-to-back can exceed it;
  a 429 from Groq surfaces as a structured `PROVIDER_ERROR`, not a crash.

## API

See [architecture.md](architecture.md) section 3 for the full endpoint list and contracts. Quick
example (the actual product is the UI at :5173 — this is for scripting/debugging):

```bash
SID=$(curl -s -X POST localhost:8000/sessions -d '{}' -H 'Content-Type: application/json' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['session_id'])")

curl -s -X POST "localhost:8000/sessions/$SID/messages" \
  -H 'Content-Type: application/json' \
  -d '{"content":"How should I think about building a growth model for a marketplace business?"}'
```

## Tests

```bash
docker compose exec backend python -m pytest          # 49 tests: unit + integration + resilience
docker compose exec backend python -m pytest -v       # verbose, see individual test names
```

Covers: session creation, message persistence, artifact linkage (including session-resume),
retrieval against the real corpus, intent routing, provider fallback (missing key / Ollama
unreachable / timeout), API validation and error shapes, and "empty retrieval never calls the
model" (the actual mechanism preventing hallucination on ungrounded questions).

`tests/MANUAL_UI_TEST_PLAN.md` covers what only a human/browser can judge — visual rendering,
responsive behavior, screen-reader behavior, and inspecting the artifact iframe's `sandbox`
attribute directly in dev tools.

## Troubleshooting

- **Missing API key**: `MODEL_PROVIDER=anthropic` or `groq` with no matching `*_API_KEY` set
  returns a structured `MISSING_API_KEY` error (503) from any message request, visible as an
  error banner in the UI — not a crash, not a silent failure. Set the key in `.env` and restart
  the backend (`docker compose up -d backend`).
- **Ollama not running / requests time out**: check `ollama ps` — if `total_duration`/
  `prompt_eval_duration` look abnormally high for a trivial prompt, you're likely
  memory-pressure-bound; see "Local model setup" above. If Ollama isn't running at all, `/health`
  reports `ollama_reachable: false` and message requests return `PROVIDER_UNAVAILABLE` (503).
- **macOS: killing the `ollama serve` process doesn't actually stop Ollama**: the Ollama.app has
  a supervisor process (`Ollama --fast-startup`) that respawns a killed `ollama serve` within
  ~2 seconds. Found while verifying the down/recovery flow directly — a `pkill -f 'ollama serve'`
  alone doesn't produce a real outage. To genuinely stop it (e.g. to reproduce the
  `PROVIDER_UNAVAILABLE` path yourself), kill both processes: `ps aux | grep -i ollama` to find
  the `Ollama --fast-startup` and `ollama serve` PIDs, then `kill <both PIDs>`. Restart with
  `open -a Ollama` (AppleScript `quit app "Ollama"` requires an interactive confirmation dialog
  and fails non-interactively).
- **Port conflicts** (`5432`, `8000`, or `5173` already in use): `docker-compose.yml` binds all
  three to fixed host ports. Find and stop whatever's using the port (`lsof -i :8000`, for
  example) or edit the `ports:` mapping in `docker-compose.yml` for the conflicting service (only
  the host-side port before the colon needs to change).
- **Postgres connection errors / migration issues**: `docker compose logs backend` shows Alembic
  output on startup (`alembic upgrade head` runs automatically before uvicorn starts). If
  migrations fail on a fresh clone, confirm `postgres` is actually healthy first
  (`docker compose ps` — should show `healthy`, not just `running`) before the backend started;
  `depends_on: condition: service_healthy` should already sequence this correctly, but a manual
  `docker compose restart backend` after Postgres reports healthy will re-run migrations if it
  raced.
- **`docker compose build` fails with a network/DNS error inside the build**: usually transient
  Docker Desktop networking — restart Docker Desktop and retry.
- **Build fails with a disk I/O error**: check host disk space (`df -h /`); Docker's virtual
  disk can't grow if the host is nearly full.
- **Code edits not showing up**: `backend/` and `frontend/` are bind-mounted with hot-reload
  (uvicorn `--reload`, Vite HMR) — no rebuild needed for code changes. Only run
  `docker compose build` when `requirements.txt` or `package.json` changes.
- **A retrieval/ingest call fails with a `huggingface.co` DNS error**: the embedding model
  (`all-MiniLM-L6-v2`) downloads on first use and is cached in the `hf_cache` Docker **volume**
  (not a bind mount) so it survives container recreation — but the very first download still
  needs network access, and a `docker compose up -d --force-recreate` before that first
  successful download will still hit the network again. If it fails on a flaky connection, just
  retry the request; once cached, embedding works fully offline for the life of that volume. This
  was found for real during Phase 6 testing — a container recreation combined with a transient
  DNS blip turned a routine test run into a 112-second failure before the volume was added.
