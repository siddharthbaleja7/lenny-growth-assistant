# The Lenny Growth Assistant

A conversational assistant that answers product and growth questions strictly from Lenny's
Podcast transcripts (RAG, cited sources), with a swappable cloud/local model backend. See
[PRD.md](PRD.md) for the product spec, [architecture.md](architecture.md) for system design, and
[design.md](design.md) for UI/UX.

## Status

Implemented: FastAPI backend, Postgres + pgvector schema, transcript ingestion pipeline,
grounded Q&A with citations, session persistence, model provider toggle (Anthropic / Ollama /
Groq), structured error handling and logging. **Pending:** frontend chat UI, Ship 30/30 essay
skill, artifact viewer. This README documents what's runnable today.

## Prerequisites

- Docker and Docker Compose
- [Ollama](https://ollama.com) installed on your **host** machine (not containerized — see
  "Deployment topology" in [architecture.md](architecture.md) for why)
- ~4GB free disk space for the backend image, more if you pull the full transcript corpus

## Quick start

```bash
cp .env.example .env
# edit .env: at minimum set MODEL_PROVIDER (ollama needs no API key; anthropic/groq do)

docker compose up -d       # postgres + backend + frontend
ollama serve &              # if not already running
ollama pull llama3.2:3b     # or your chosen model — see "Local model setup" below

curl http://localhost:8000/health
```

`/health` should return `{"status":"ok","db":"ok","provider":"...","ollama_reachable":true}`.

The committed sample corpus (`data/sample/`, 5 transcripts) lets ingestion run without any
network fetch:

```bash
docker compose exec backend python scripts/ingest.py
```

To use the full 269-episode corpus instead, run `scripts/fetch_transcripts.sh` first (clones
into gitignored `data/raw/`), then re-run `ingest.py` — it automatically prefers `data/raw/`
over `data/sample/` when present.

## Environment variables

See [.env.example](.env.example) for the full list with inline comments — it marks each
variable required vs. optional and groups them by which `MODEL_PROVIDER` needs them. Never
commit your real `.env`.

## Local model setup

**Default: `llama3.2:3b`** (~2GB). This was **not** the original plan — see the note below if
your machine has more RAM than the dev machine this was built on.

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
responses reliably during testing.

**If your machine has 16GB+ RAM**, switch to a larger model for meaningfully better answer
quality:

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
  indefinite hang.

## Cloud model setup

- **Anthropic** (`MODEL_PROVIDER=anthropic`) — the intended production/eval path. Set
  `ANTHROPIC_API_KEY` in `.env`. No key configured returns a structured `MISSING_API_KEY` error
  (503), not a crash.
- **Groq** (`MODEL_PROVIDER=groq`) — a **temporary interim dev/testing option**, not part of the
  submitted architecture's fixed provider set (see PRD.md assumption #5). Added because no
  Anthropic key was available during development. Set `GROQ_API_KEY` (free tier at
  [console.groq.com](https://console.groq.com/keys)). Default model is `openai/gpt-oss-120b` —
  check `GET https://api.groq.com/openai/v1/models` with your key if that model becomes
  unavailable, Groq's lineup changes over time.

## API

See [architecture.md](architecture.md) section 3 for the full endpoint list and contracts. Quick
example:

```bash
SID=$(curl -s -X POST localhost:8000/sessions -d '{}' -H 'Content-Type: application/json' \
  | python3 -c "import sys,json;print(json.load(sys.stdin)['session_id'])")

curl -s -X POST "localhost:8000/sessions/$SID/messages" \
  -H 'Content-Type: application/json' \
  -d '{"content":"How should I think about building a growth model for a marketplace business?"}'
```

## Tests

```bash
docker compose exec backend python -m pytest
```

## Troubleshooting

- **`docker compose build` fails with a network/DNS error inside the build**: usually transient
  Docker Desktop networking — restart Docker Desktop and retry.
- **Build fails with a disk I/O error**: check host disk space (`df -h /`); Docker's virtual
  disk can't grow if the host is nearly full.
- **Ollama requests time out**: check `ollama ps` — if `total_duration`/`prompt_eval_duration`
  look abnormally high for a trivial prompt, you're likely memory-pressure-bound; see "Local
  model setup" above.
- **Code edits not showing up**: `backend/` and `frontend/` are bind-mounted with hot-reload
  (uvicorn `--reload`, Vite HMR) — no rebuild needed for code changes. Only run
  `docker compose build` when `requirements.txt` or `package.json` changes.
- **A retrieval/ingest call fails with a `huggingface.co` DNS error**: the embedding model
  (`all-MiniLM-L6-v2`) downloads on first use and is cached in the `hf_cache` Docker volume so
  it survives container recreation — but the very first download still needs network access.
  If it fails on a flaky connection, just retry the request; once cached, embedding works fully
  offline (no repeat network calls) for the life of that volume.
